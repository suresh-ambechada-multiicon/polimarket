"""MyNeta parsing, against real page shapes."""

from __future__ import annotations

from polimarket.collectors.myneta import (
    parse_candidate_detail,
    parse_candidate_list,
    parse_money,
)

LIST_HTML = """
<table><tr><th>SNo</th><th>Candidate</th><th>Party</th><th>Criminal Cases</th>
<th>Education</th><th>Age</th><th>Total Assets</th><th>Liabilities</th></tr>
<tr><td>1</td><td><a href="candidate.php?candidate_id=5654">Ayar Mulubhai Bera Winner</a></td>
    <td>BJP</td><td>0</td><td>10th Pass</td><td>57</td>
    <td>Rs&nbsp;5,93,58,379 ~ 5&nbsp;Crore+</td><td>Rs&nbsp;2,82,478 ~ 2&nbsp;Lacs+</td></tr>
<tr><td>2</td><td><a href="candidate.php?candidate_id=5648">Bukhari Yakub</a></td>
    <td>AIMIM</td><td>2</td><td>8th Pass</td><td>29</td><td></td><td></td></tr></table>
"""

# Nested exactly as MyNeta serves it: an outer table wrapping the inner one.
DETAIL_HTML = """
<h2>AYAR MULUBHAI HARDASBHAI BERA (Winner)</h2>
<table><tr><td>Assets:</td><td>Rs&nbsp;5,93,58,379 ~5&nbsp;Crore+</td></tr>
       <tr><td>Liabilities:</td><td>Rs&nbsp;2,82,478 ~2&nbsp;Lacs+</td></tr></table>
<table><tr><td>Other Elections</td></tr>
  <tr><td>Declaration in</td><td>Declared Assets</td><td>Declared Cases</td></tr>
  <tr><td>Gujarat 2012</td><td>Rs1,71,99,453 ~1 Crore+</td><td>0</td></tr>
  <tr><td>Click here for more detail</td></tr></table>
<table><tr><th>Relation Type</th><th>PAN Given</th><th>Financial Year</th>
           <th>Total Income Shown in ITR</th></tr>
  <tr><td>self</td><td>Y</td><td>2021 - 2022</td><td>2021 - 2022 ** Rs 2,05,610</td></tr>
  <tr><td>spouse</td><td>N</td><td>None</td><td>None ** Rs 0 ~</td></tr></table>
<table><tr><th>Sr No</th><th>Description</th><th>self</th><th>spouse</th><th>huf</th>
           <th>dependent1</th><th>dependent2</th><th>dependent3</th></tr>
  <tr><td>i</td><td>Agricultural Land</td><td>Verad Khata No 1917, Value 18300000</td>
      <td>Nil</td><td>Nil</td><td>Nil</td><td>Nil</td><td>Nil</td>
      <td>Rs 3,41,900 3 Lacs+</td></tr>
  <tr><td>Total Current Market Value</td><td>4,54,00,000 4 Crore+</td><td>Nil</td>
      <td>Nil</td><td>Nil</td><td>Nil</td><td>Nil</td><td>Rs 4,54,00,000</td></tr></table>
<table><tr><td>Self Proprietor Indian Road Lines Spouse Housewife</td><td>Self</td>
           <td>Proprietor Indian Road Lines</td><td>Spouse</td><td>Housewife</td></tr>
  <table><tr><td>Self</td><td>Proprietor Indian Road Lines</td></tr>
         <tr><td>Spouse</td><td>Housewife</td></tr></table></table>
<table><tr><td>Details of contracts entered by the candidate</td><td>No</td></tr>
  <tr><td>Details of contracts entered into by spouse</td><td>Yes</td></tr></table>
<table><tr><th>Serial No.</th><th>IPC Sections Applicable</th>
           <th>Other Details / Other Acts / Sections Applicable</th></tr>
  <tr><td>1</td><td>323</td><td>II Fir No:20/11, Judi.Magi.Khambhaliya 14-09-2011</td></tr>
  <tr><td>2</td><td></td><td>II Fir No:21/8, Judi.Magi.Khambhaliya 25-07-2008</td></tr></table>
<table><tr><td>Name</td><td></td></tr><tr><td>Email</td></tr><tr><td>Phone No</td></tr>
  <tr><td>Enter your discrepancy</td></tr></table>
"""


def test_money_takes_the_exact_figure_not_adrs_rounding():
    assert parse_money("Rs\xa05,93,58,379 ~ 5\xa0Crore+") == 59358379.0
    assert parse_money("Rs 0 ~") == 0.0
    assert parse_money("Nil") is None
    assert parse_money(None) is None


def test_winner_suffix_becomes_a_flag_not_part_of_the_name():
    rows = parse_candidate_list(LIST_HTML)
    assert [r.name for r in rows] == ["Ayar Mulubhai Bera", "Bukhari Yakub"]
    assert [r.is_winner for r in rows] == [True, False]
    assert rows[0].candidate_id == 5654
    assert rows[0].total_assets == 59358379.0
    assert rows[1].total_assets is None


def test_detail_parses_every_block():
    d = parse_candidate_detail(DETAIL_HTML)
    assert d.summary_assets_inr == 59358379.0
    assert d.summary_liabilities_inr == 282478.0
    assert d.past_elections == [
        {"election": "Gujarat 2012", "assets_inr": 17199453.0, "declared_cases": 0}]
    assert [(i["relation"], i["pan_given"]) for i in d.income] == [("SELF", True), ("SPOUSE", False)]
    assert d.income[0]["total_income_inr"] == 205610.0


def test_nested_tables_do_not_duplicate_professions():
    """MyNeta wraps these blocks, so find_all visits them twice."""
    d = parse_candidate_detail(DETAIL_HTML)
    assert [(x["relation"], x["value"]) for x in d.professions] == [
        ("SELF", "Proprietor Indian Road Lines"), ("SPOUSE", "Housewife")]


def test_government_contract_yes_is_distinguished_from_no():
    d = parse_candidate_detail(DETAIL_HTML)
    assert len(d.govt_contracts) == 2
    flags = {c["party"].split("by ")[-1]: c["has_contract"] for c in d.govt_contracts}
    assert flags["spouse"] is True
    assert any(not c["has_contract"] for c in d.govt_contracts)


def test_declared_cases_keep_fir_references():
    """FIR numbers are part of the statutory disclosure, not §7 redaction targets."""
    d = parse_candidate_detail(DETAIL_HTML)
    assert len(d.cases) == 2
    assert d.cases[0]["ipc_sections"] == "323"
    assert "Fir No:20/11" in d.cases[0]["other_details"]


def test_the_discrepancy_form_is_never_read_as_data():
    """That table carries Name/Email/Phone No labels."""
    d = parse_candidate_detail(DETAIL_HTML)
    blob = repr(d)
    assert "Phone No" not in blob and "Enter your discrepancy" not in blob


def test_totals_row_does_not_become_a_fabricated_asset():
    d = parse_candidate_detail(DETAIL_HTML)
    assert all("Total" not in a["category"] for a in d.assets)
    assert any(t["relation"] == "SELF" and t["value_inr"] == 45400000.0 for t in d.totals)


NA_CONTRACTS_HTML = """
<h2>SOMEONE</h2>
<table><tr><td>Details of contracts entered by the candidate</td><td>NA</td></tr>
  <tr><td>Details of contracts entered into by spouse</td><td>No</td></tr>
  <tr><td>Details of contracts entered into by dependent</td><td>Yes - supply contract</td></tr>
</table>
"""


def test_na_is_not_an_affirmative_contract_declaration():
    """"NA" is the absence of a declaration. Reading it as a Yes flagged 28
    candidates as holding government contracts when all had answered NA --
    a false state-business claim about a named person."""
    d = parse_candidate_detail(NA_CONTRACTS_HTML)
    states = {c["party"].split("by ")[-1]: c["state"] for c in d.govt_contracts}
    assert states["the candidate"] == "NOT_STATED"
    assert states["spouse"] == "NO"
    assert states["dependent"] == "YES"
    assert [c["has_contract"] for c in d.govt_contracts] == [False, False, True]


PENDING_CASE_HTML = """
<h2>SOMEONE</h2>
<table><tr><th>Serial No.</th><th>FIR No.</th><th>Case No.</th><th>Court</th>
  <th>IPC Sections Applicable</th><th>Other Details / Other Acts / Sections Applicable</th>
  <th>Charges Framed</th><th>Date on which charges were framed</th>
  <th>Appeal Filed</th><th>Details and present status of appeal</th></tr>
<tr><td>1</td><td>1185002210348, Dwarka P.S.</td><td>CC 762/2021</td>
    <td>Principal Senior Civil Court Dwarka</td><td>501</td>
    <td>Section 66(c), 67, 67(A) IT Act</td><td>Yes</td><td>04 Jun 2021</td>
    <td>No</td><td></td><td></td></tr></table>
<table><tr><th>Serial No.</th><th>Case No.</th><th>Court</th>
  <th>IPC Sections Applicable</th><th>Other Details / Other Acts / Sections Applicable</th>
  <th>Punishment Imposed</th><th>Date on which convicted</th><th>Appeal Filed</th>
  <th>Details and present status of appeal</th></tr>
<tr><td>--------- No Cases --------</td></tr></table>
"""


def test_case_columns_are_mapped_from_the_header_not_by_position():
    """The narrow 3-column assumption read "FIR No" as the IPC sections."""
    d = parse_candidate_detail(PENDING_CASE_HTML)
    assert len(d.cases) == 1
    case = d.cases[0]
    assert case["kind"] == "PENDING_CHARGES_FRAMED"
    assert case["ipc_sections"] == "501"
    assert case["case_no"] == "CC 762/2021"
    assert case["fir_no"].startswith("1185002210348")
    assert case["court"] == "Principal Senior Civil Court Dwarka"
    assert case["framed_on"] == "04 Jun 2021"
    assert case["appeal_filed"] == "No"
    assert "IT Act" in case["other_details"]


def test_a_no_cases_placeholder_row_is_not_a_case():
    d = parse_candidate_detail(PENDING_CASE_HTML)
    assert all(c["serial"] is not None for c in d.cases)
    assert not any(c["kind"] == "CONVICTION" for c in d.cases)


CONVICTION_HTML = """
<h2>SOMEONE</h2>
<table><tr><th>Serial No.</th><th>Case No.</th><th>Court</th>
  <th>IPC Sections Applicable</th><th>Other Details</th><th>Punishment Imposed</th>
  <th>Date on which convicted</th><th>Appeal Filed</th></tr>
<tr><td>1</td><td>CC 5/2015</td><td>JMFC Dwarka</td><td>323</td><td></td>
    <td>Fine Rs 500</td><td>12 Mar 2016</td><td>Yes</td></tr></table>
"""


def test_a_conviction_is_never_recorded_as_a_pending_charge():
    """ALLEGATION != FINDING != CONVICTION -- the distinction comes from the
    table's own columns, never inferred."""
    d = parse_candidate_detail(CONVICTION_HTML)
    assert len(d.cases) == 1
    assert d.cases[0]["kind"] == "CONVICTION"
    assert d.cases[0]["sentence"] == "Fine Rs 500"
    assert d.cases[0]["convicted_on"] == "12 Mar 2016"
