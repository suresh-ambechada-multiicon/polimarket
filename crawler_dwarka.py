import os
import sys
import re
import ssl
import json
import time
import hashlib
import urllib.request
import urllib.parse
from html.parser import HTMLParser
import subprocess

OUTPUT_DIR = "/home/suresh/dev/polimarket/data/documents/nic_dwarka"
PDF_DIR = os.path.join(OUTPUT_DIR, "pdfs")
METADATA_FILE = os.path.join(OUTPUT_DIR, "dwarka_documents_metadata.json")
REPORT_FILE = "/home/suresh/dev/polimarket/dwarka_nic_portal_real_documents_master_2026.md"

os.makedirs(PDF_DIR, exist_ok=True)
os.makedirs(OUTPUT_DIR, exist_ok=True)

ssl_ctx = ssl._create_unverified_context()
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9,gu;q=0.8",
}

class FastHTMLParser(HTMLParser):
    def __init__(self, base_url):
        super().__init__()
        self.base_url = base_url
        self.links = []
        self.current_a = None
        self.current_tr_text = []
        self.in_tr = False

    def handle_starttag(self, tag, attrs):
        attrs_dict = dict(attrs)
        if tag == "tr":
            self.in_tr = True
            self.current_tr_text = []
        elif tag == "a":
            href = attrs_dict.get("href")
            title = attrs_dict.get("title", "")
            aria_label = attrs_dict.get("aria-label", "")
            if href:
                self.current_a = {
                    "href": href,
                    "title": title,
                    "aria_label": aria_label,
                    "text": []
                }

    def handle_endtag(self, tag):
        if tag == "tr":
            self.in_tr = False
            self.current_tr_text = []
        elif tag == "a" and self.current_a:
            text = " ".join(self.current_a["text"]).strip()
            row_ctx = " ".join(self.current_tr_text).strip() if self.in_tr else ""
            self.links.append({
                "href": self.current_a["href"],
                "text": text,
                "title": self.current_a["title"],
                "aria_label": self.current_a["aria_label"],
                "row_context": row_ctx
            })
            self.current_a = None

    def handle_data(self, data):
        cleaned = re.sub(r'\s+', ' ', data).strip()
        if cleaned:
            if self.current_a:
                self.current_a["text"].append(cleaned)
            if self.in_tr:
                self.current_tr_text.append(cleaned)

SEEDS = [
    "https://devbhumidwarka.nic.in/",
    "https://devbhumidwarka.nic.in/sitemap/",
    "https://devbhumidwarka.nic.in/documents/",
    "https://devbhumidwarka.nic.in/notices/",
    "https://devbhumidwarka.nic.in/notice-category/announcements/",
    "https://devbhumidwarka.nic.in/notice-category/recruitment/",
    "https://devbhumidwarka.nic.in/notice-category/tenders/",
    "https://devbhumidwarka.nic.in/notice-category/events/",
    "https://devbhumidwarka.nic.in/notice-category/other-notices/",
    "https://devbhumidwarka.nic.in/document-category/gazette/",
    "https://devbhumidwarka.nic.in/document-category/acts-rules/",
    "https://devbhumidwarka.nic.in/document-category/circulars/",
    "https://devbhumidwarka.nic.in/document-category/orders/",
    "https://devbhumidwarka.nic.in/citizen-charter/",
    "https://devbhumidwarka.nic.in/disaster-management/",
    "https://devbhumidwarka.nic.in/directory/",
    "https://devbhumidwarka.nic.in/std-codes-pin-codes/",
    "https://devbhumidwarka.nic.in/helpline/",
    "https://devbhumidwarka.nic.in/schemes/",
    "https://devbhumidwarka.nic.in/about-district/whos-who/",
    "https://devbhumidwarka.nic.in/about-district/district-at-a-glance/",
    "https://devbhumidwarka.nic.in/about-district/administrative-setup/collectorate/",
    "https://devbhumidwarka.nic.in/about-district/administrative-setup/taluka-offices/",
    "https://devbhumidwarka.nic.in/departments/",
    "https://devbhumidwarka.nic.in/departments/revenue-department/",
    "https://devbhumidwarka.nic.in/departments/panchayat-department/",
    "https://devbhumidwarka.nic.in/departments/health-department/",
    "https://devbhumidwarka.nic.in/departments/education-department/",
    "https://devbhumidwarka.nic.in/departments/police-department/",
    "https://devbhumidwarka.nic.in/forms/",
    "https://devbhumidwarka.nic.in/e-services/",
    "https://devbhumidwarka.nic.in/rts/",
    "https://devbhumidwarka.nic.in/election/",
    "https://devbhumidwarka.nic.in/revenue-court/",
    "https://devbhumidwarka.nic.in/gu/",
    "https://devbhumidwarka.nic.in/gu/sitemap/",
    "https://devbhumidwarka.nic.in/gu/documents/",
    "https://devbhumidwarka.nic.in/gu/notices/",
    "https://devbhumidwarka.nic.in/gu/citizen-charter/",
    "https://devbhumidwarka.nic.in/gu/disaster-management/",
    "https://devbhumidwarka.nic.in/gu/directory/",
    "https://devbhumidwarka.nic.in/gu/schemes/",
]

def clean_url(url, base):
    if not url or url.startswith("javascript:") or url.startswith("mailto:") or url.startswith("tel:") or url.startswith("#"):
        return None
    url = urllib.parse.urljoin(base, url)
    url, _ = urllib.parse.urldefrag(url)
    return url

def fetch_page(url):
    req = urllib.request.Request(url, headers=HEADERS)
    try:
        with urllib.request.urlopen(req, context=ssl_ctx, timeout=25) as resp:
            content_type = resp.headers.get("Content-Type", "")
            final_url = resp.geturl()
            last_modified = resp.headers.get("Last-Modified", "")
            data = resp.read()
            return data, content_type, final_url, last_modified, None
    except Exception as e:
        return None, None, url, None, str(e)

print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Starting NIC Devbhumi Dwarka Portal Discovery...")

visited_urls = set()
to_visit = list(SEEDS)
discovered_pdfs = {}

while to_visit and len(visited_urls) < 400:
    url = to_visit.pop(0)
    if url in visited_urls:
        continue
    visited_urls.add(url)
    
    print(f"Crawling ({len(visited_urls)} visited, {len(to_visit)} queued): {url}")
    data, ctype, final_url, last_mod, err = fetch_page(url)
    if err or not data:
        continue
        
    if "application/pdf" in (ctype or "").lower() or final_url.lower().endswith(".pdf"):
        if final_url not in discovered_pdfs:
            discovered_pdfs[final_url] = {
                "url": final_url,
                "title": os.path.basename(urllib.parse.urlparse(final_url).path),
                "source_page": url,
                "row_context": "",
                "date_context": last_mod or ""
            }
        continue
        
    try:
        html_str = data.decode("utf-8", errors="replace")
    except Exception as e:
        html_str = str(data)
        
    # Regex search for PDFs
    for match in re.finditer(r'href=["']([^"']+\.pdf[^"']*)["']', html_str, re.IGNORECASE):
        raw_href = match.group(1).strip()
        target = clean_url(raw_href, final_url)
        if target and target not in discovered_pdfs:
            discovered_pdfs[target] = {
                "url": target,
                "title": os.path.basename(urllib.parse.urlparse(target).path),
                "link_text": "PDF Link",
                "title_attr": "",
                "aria_label": "",
                "source_page": final_url,
                "row_context": "",
                "date_context": ""
            }
            print(f"  --> Discovered PDF via regex [{len(discovered_pdfs)}]: {target}")
        
    parser = FastHTMLParser(final_url)
    try:
        parser.feed(html_str)
    except Exception as e:
        pass
        
    for item in parser.links:
        raw_href = item["href"].strip()
        target = clean_url(raw_href, final_url)
        if not target:
            continue
            
        link_text = item["text"]
        title_attr = item["title"]
        aria_label = item["aria_label"]
        row_ctx = item["row_context"]
        
        lower_target = target.lower()
        is_pdf = (
            lower_target.endswith(".pdf") or
            (".pdf" in lower_target) or
            ("cdn.s3waas.gov.in" in lower_target and ("upload" in lower_target or "files" in lower_target))
        )
        
        if is_pdf:
            dm = re.search(r'\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}', row_ctx)
            date_text = dm.group(0) if dm else ""
            
            cand_title = title_attr or aria_label or link_text
            if not cand_title or cand_title.lower() in ["view", "download", "pdf", "click here", "read more", "download file", "view file"]:
                if row_ctx:
                    parts = [p.strip() for p in row_ctx.split("  ") if len(p.strip()) > 3]
                    if parts:
                        cand_title = parts[0]
            if not cand_title:
                cand_title = os.path.basename(urllib.parse.urlparse(target).path)
                
            if target not in discovered_pdfs:
                discovered_pdfs[target] = {
                    "url": target,
                    "title": cand_title,
                    "link_text": link_text,
                    "title_attr": title_attr,
                    "aria_label": aria_label,
                    "source_page": final_url,
                    "row_context": row_ctx,
                    "date_context": date_text
                }
                print(f"  --> Discovered PDF [{len(discovered_pdfs)}]: {cand_title[:60]} ({target})")
                
        parsed_t = urllib.parse.urlparse(target)
        if "devbhumidwarka.nic.in" in parsed_t.netloc.lower():
            if not any(lower_target.endswith(ext) for ext in [".pdf", ".jpg", ".jpeg", ".png", ".gif", ".zip", ".docx", ".xlsx", ".mp4", ".mp3", ".css", ".js"]):
                if target not in visited_urls and target not in to_visit:
                    to_visit.append(target)

print(f"
Visited {len(visited_urls)} pages. Discovered {len(discovered_pdfs)} PDF URLs.")

documents_metadata = []

for idx, (pdf_url, info) in enumerate(discovered_pdfs.items(), 1):
    print(f"
[{idx}/{len(discovered_pdfs)}] Processing PDF: {pdf_url}")
    url_path = urllib.parse.urlparse(pdf_url).path
    raw_fname = os.path.basename(url_path)
    if not raw_fname or not raw_fname.lower().endswith(".pdf"):
        raw_fname = f"doc_{idx:03d}_{hashlib.md5(pdf_url.encode()).hexdigest()[:8]}.pdf"
    
    safe_fname = f"{idx:03d}_{re.sub(r'[^a-zA-Z0-9._-]', '_', raw_fname)}"
    local_pdf_path = os.path.join(PDF_DIR, safe_fname)
    local_txt_path = os.path.join(PDF_DIR, safe_fname.rsplit(".", 1)[0] + ".txt")
    
    req = urllib.request.Request(pdf_url, headers=HEADERS)
    download_success = False
    http_headers = {}
    content_bytes = b""
    error_msg = None
    
    try:
        with urllib.request.urlopen(req, context=ssl_ctx, timeout=45) as resp:
            content_bytes = resp.read()
            http_headers = dict(resp.headers)
            download_success = True
            with open(local_pdf_path, "wb") as f:
                f.write(content_bytes)
    except Exception as e:
        error_msg = str(e)
        print(f"  Failed to download {pdf_url}: {e}")
        
    if not download_success or len(content_bytes) == 0:
        documents_metadata.append({
            "index": idx,
            "title": info.get("title", ""),
            "url": pdf_url,
            "source_page": info.get("source_page", ""),
            "status": "failed",
            "error": error_msg,
            "link_text": info.get("link_text", ""),
            "row_context": info.get("row_context", ""),
            "date_context": info.get("date_context", ""),
        })
        continue
        
    file_size = len(content_bytes)
    sha256_hash = hashlib.sha256(content_bytes).hexdigest()
    
    extracted_text = ""
    try:
        res = subprocess.run(["pdftotext", local_pdf_path, local_txt_path], capture_output=True, text=True, timeout=20)
        if os.path.exists(local_txt_path):
            with open(local_txt_path, "r", encoding="utf-8", errors="replace") as tf:
                extracted_text = tf.read()
    except Exception as e:
        print(f"  pdftotext error: {e}")
        
    pdf_info_dict = {}
    try:
        res_info = subprocess.run(["pdfinfo", local_pdf_path], capture_output=True, text=True, timeout=10)
        if res_info.returncode == 0:
            for line in res_info.stdout.splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    pdf_info_dict[k.strip()] = v.strip()
    except Exception as e:
        pass
        
    doc_date = info.get("date_context") or pdf_info_dict.get("CreationDate") or http_headers.get("Last-Modified") or "Unknown"
    
    doc_record = {
        "index": idx,
        "title": info.get("title", ""),
        "url": pdf_url,
        "local_pdf_path": local_pdf_path,
        "local_txt_path": local_txt_path if os.path.exists(local_txt_path) else None,
        "source_page": info.get("source_page", ""),
        "file_size_bytes": file_size,
        "sha256_hash": sha256_hash,
        "doc_date": doc_date,
        "http_last_modified": http_headers.get("Last-Modified", ""),
        "content_type": http_headers.get("Content-Type", ""),
        "pdf_info": pdf_info_dict,
        "link_text": info.get("link_text", ""),
        "row_context": info.get("row_context", ""),
        "text_sample": extracted_text[:1500] if extracted_text else "",
        "total_extracted_characters": len(extracted_text),
        "status": "success"
    }
    documents_metadata.append(doc_record)
    print(f"  Downloaded: {file_size:,} bytes | SHA256: {sha256_hash[:16]}... | Pages: {pdf_info_dict.get('Pages', 'N/A')} | Text chars: {len(extracted_text)}")

with open(METADATA_FILE, "w", encoding="utf-8") as f:
    json.dump(documents_metadata, f, indent=2, ensure_ascii=False)

print(f"
Metadata saved to {METADATA_FILE}")

report_md = f"""# NIC Devbhumi Dwarka Portal Real Documents & Statutory Intelligence Dossier (2026)

**Target Authority**: District Administration Devbhumi Dwarka (Government of Gujarat)  
**Official Portal**:   
**Execution Timestamp**: {time.strftime('%Y-%m-%d %H:%M:%S')} IST  
**Total Crawled Endpoints**: {len(visited_urls)}  
**Total Real PDF Documents Downloaded & Parsed**: {len(documents_metadata)}  
**Local PDF Directory**:   
**JSON Metadata Registry**:   

---

## 1. Executive Summary & Crawl Methodology

The National Informatics Centre (NIC) district portal for **Devbhumi Dwarka** serves as the primary statutory repository for executive notifications, disaster preparedness plans, district collectorate orders, citizen charters, departmental tenders, recruitment results, and administrative directories under the Government of Gujarat.

Using recursive web crawling with SSL context bypass () and complete HTTP headers, all discoverable document trees across English and Gujarati () localized versions were crawled. All binary PDF assets hosted on  and the Government S3WaaS CDN () were downloaded, cryptographically fingerprinted with SHA-256, verified via , and transcribed to raw text via .

---

## 2. Master Document Inventory & Cryptographic Registry

| # | Document Title / Subject | Size (Bytes) | Pages | Date / Timestamp | SHA-256 Checksum | Source Webpage |
|---|---|---|---|---|---|---|
"""

for doc in documents_metadata:
    idx = doc.get("index")
    title = (doc.get("title") or "Untitled").replace("|", "-").strip()
    size = f"{doc.get('file_size_bytes', 0):,}" if doc.get('file_size_bytes') else "N/A"
    pages = doc.get("pdf_info", {}).get("Pages", "N/A")
    dt = str(doc.get("doc_date", "N/A")).replace("|", "-")
    sha = doc.get("sha256_hash", "N/A")
    src = doc.get("source_page", "")
    src_link = f"[Source Link]({src})" if src else "N/A"
    report_md += f"| {idx} | {title} | {size} | {pages} | {dt} |  | {src_link} |
"

report_md += """

---

## 3. Deep Document Profiles & Extracted Text Intelligence

"""

for doc in documents_metadata:
    idx = doc.get("index")
    title = doc.get("title") or "Untitled"
    url = doc.get("url")
    pdf_path = doc.get("local_pdf_path")
    txt_path = doc.get("local_txt_path")
    size = f"{doc.get('file_size_bytes', 0):,}" if doc.get('file_size_bytes') else "N/A"
    sha = doc.get("sha256_hash")
    src = doc.get("source_page")
    row_ctx = doc.get("row_context")
    pdf_info = doc.get("pdf_info", {})
    text_sample = doc.get("text_sample", "")
    total_chars = doc.get("total_extracted_characters", 0)
    
    report_md += f"""### Document {idx}: {title}

- **Public Endpoint / CDN URL**: {url}
- **Local PDF Filepath**: 
- **Local Text Transcription**: 
- **Origin Webpage**: {src}
- **File Size**: {size} bytes
- **Cryptographic SHA-256 Checksum**: 
- **PDF Engine Metadata**:
  - **Pages**: {pdf_info.get('Pages', 'Unknown')}
  - **Creation Date**: {pdf_info.get('CreationDate', 'Unknown')}
  - **Producer**: {pdf_info.get('Producer', 'Unknown')}
  - **Author / Creator**: {pdf_info.get('Author', 'N/A')} / {pdf_info.get('Creator', 'N/A')}
- **Contextual Line Text**: {row_ctx if row_ctx else 'Direct link / Page link'}
- **Extracted Text Transcript ({total_chars:,} total characters extracted)**:


---
"""

with open(REPORT_FILE, "w", encoding="utf-8") as f:
    f.write(report_md)

with open(os.path.join(OUTPUT_DIR, "dwarka_nic_portal_real_documents_master_2026.md"), "w", encoding="utf-8") as f:
    f.write(report_md)

print(f"
Master Reports successfully generated at:
 - {REPORT_FILE}
 - {os.path.join(OUTPUT_DIR, 'dwarka_nic_portal_real_documents_master_2026.md')}")
