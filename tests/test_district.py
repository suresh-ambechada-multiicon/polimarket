"""District-site parsers, against markup and PDF shapes seen live."""

from __future__ import annotations

from polimarket.collectors.district import (
    canonical_taluka,
    parse_gp_lines,
    names_match,
    parse_constituencies,
    parse_gp_pdf,
    parse_panchayat_index,
    strip_honorific,
)

PANCHAYAT_HTML = """
<table><tr><th>તાલુકા</th><th>ગ્રામ પંચાયતોની સંખ્યા</th><th>યાદી</th></tr>
<tr><td>Khambhaliya</td><td>86</td><td><a href="https://cdn.example/gp-kh.pdf">GP (PDF)</a></td></tr>
<tr><td>Bhanvad</td><td>52</td><td><a href="https://cdn.example/gp-bh.pdf">GP (PDF)</a></td></tr>
<tr><td>Dwarka</td><td>39</td><td><a href="https://cdn.example/gp-dw.pdf">GP (PDF)</a></td></tr>
<tr><td>Kalyanpur</td><td>62</td><td><a href="https://cdn.example/gp-ka.pdf">GP (PDF)</a></td></tr>
<tr><td>Total</td><td>239</td><td>no link</td></tr></table>
"""

CONSTITUENCY_HTML = """
<table><tr><th>Constituency</th><th>MP Name</th><th>Contact</th><th>Email ID</th></tr>
<tr><td>12 – Jamnagar Parliament Constituency</td><td>Shri Punamben Madam</td>
    <td>0288-2670100</td><td>x[at]sansad[dot]nic[dot]in</td></tr></table>
<table><tr><th>Constituency</th><th>MLA Name</th><th>Contact</th><th>Email ID</th></tr>
<tr><td>81-Khambhaliya Constituency</td><td>Shri Mulubhai Bera</td><td>0288-2540193</td><td>y</td></tr>
<tr><td>82- Dwarka Constituency</td><td>Shri Pabubha Manek</td><td>02892-235011</td><td>z</td></tr></table>
"""


def test_site_taluka_labels_map_to_revenue_names():
    """'Dwarka' taluka on the panchayat page is Okhamandal."""
    assert canonical_taluka("Dwarka") == "Okhamandal"
    assert canonical_taluka("Khambhalia") == "Khambhaliya"
    assert canonical_taluka("Nowhere") is None


def test_panchayat_index_reads_counts_and_skips_the_total_row():
    entries = parse_panchayat_index(PANCHAYAT_HTML)
    assert {e.taluka: e.declared_count for e in entries} == {
        "Khambhaliya": 86, "Bhanvad": 52, "Okhamandal": 39, "Kalyanpur": 62}
    assert sum(e.declared_count for e in entries) == 239


def test_constituency_table_yields_roles_and_numbers():
    people = parse_constituencies(CONSTITUENCY_HTML)
    assert [(p["role"], p["constituency_number"]) for p in people] == [
        ("MP", "12"), ("MLA", "81"), ("MLA", "82")]
    assert strip_honorific(people[0]["name_raw"]) == "Punamben Madam"


def test_contact_columns_are_never_extracted():
    """§7 keeps phone and email out of the database entirely."""
    for person in parse_constituencies(CONSTITUENCY_HTML):
        joined = " ".join(person.values())
        assert "0288" not in joined and "[at]" not in joined


def test_transliteration_variants_match_the_same_person():
    assert names_match("Punamben Madam", "Poonamben Maadam")[0]
    assert names_match("Pabubha Manek", "Pabubha Virambha Manek")[0]
    assert not names_match("Mulubhai Bera", "Mulubhai Kandoriya")[0]
    assert not names_match("Isudan Gadhvi", "Mulubhai Bera")[0]


def test_gp_rows_are_validated_against_their_taluka():
    """A row naming another taluka is an anomaly, not a silent import."""
    names, anomalies = parse_gp_lines(
        "\n".join([
            "Sr.No Taluka GP Name",
            "1 Khambhalia Ramnagar",
            "2 Khambhalia Devaliya A",
            "3 Bhanvad Manpar",
            "4 Khambhalia KABAR VISOTRI",
        ]),
        "Khambhaliya",
    )
    assert names == ["Ramnagar", "Devaliya A", "KABAR VISOTRI"]
    assert any("Bhanvad" in a for a in anomalies)


def test_multi_word_gp_names_and_mixed_case_survive():
    names, anomalies = parse_gp_lines(
        "1 Khambhalia ATHMNA BARA\n2 Khambhalia Devaliya A\n3 Khambhalia KABAR VISOTRI",
        "Khambhaliya")
    assert names == ["ATHMNA BARA", "Devaliya A", "KABAR VISOTRI"]
    assert anomalies == []


def test_duplicate_serials_are_flagged():
    names, anomalies = parse_gp_lines(
        "1 Khambhalia Ramnagar\n1 Khambhalia Datrana", "Khambhaliya")
    assert len(names) == 2
    assert any("duplicate serial" in a for a in anomalies)


def test_a_pdf_without_a_text_layer_reports_the_need_for_ocr():
    import io

    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    buffer = io.BytesIO()
    writer.write(buffer)

    names, anomalies = parse_gp_pdf(buffer.getvalue(), "Khambhaliya")
    assert names == []
    assert any("OCR" in a for a in anomalies)


def test_a_corrupt_download_is_an_anomaly_not_a_crash():
    names, anomalies = parse_gp_pdf(b"not a pdf at all", "Khambhaliya")
    assert names == []
    assert any("unreadable PDF" in a for a in anomalies)


def test_gp_pdfs_are_matched_to_talukas_by_filename(tmp_path):
    """GP-Dwarka.pdf is the Okhamandal list -- the site's label, not the
    revenue name."""
    from polimarket.collectors.district import canonical_taluka

    for stem in ("GP-Khambhaliya", "GP-Bhanvad", "GP-Dwarka", "GP-Kalyanpur"):
        label = stem.split("-", 1)[1]
        assert canonical_taluka(label) is not None, stem
    assert canonical_taluka("Dwarka") == "Okhamandal"


def test_from_dir_reports_missing_files_rather_than_failing_silently(conn, tmp_path):
    """An empty directory must name every taluka it could not find."""
    from polimarket.collectors import district
    from polimarket.db import transaction
    from polimarket.seed import dwarka

    with transaction(conn):
        dwarka.load(conn)

    class IndexOnlyFetcher:
        ingest_run_id = None

        def get(self, url, *, source_slug, params=None, snapshot=True, **kw):
            class Result:
                def text(self_inner, encoding="utf-8"):
                    return PANCHAYAT_HTML
            return Result()

    with transaction(conn):
        stats = district.collect_gram_panchayats_from_dir(
            conn, IndexOnlyFetcher(), tmp_path)

    assert stats["gps_loaded"] == 0
    assert sorted(stats["missing_files"]) == [
        "Bhanvad", "Kalyanpur", "Khambhaliya", "Okhamandal"]
