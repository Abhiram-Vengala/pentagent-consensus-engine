"""SYNTHETIC documents for the CASI tests, built in code. They copy the LAYOUT the parsers expect,
not the official wording. Passing tests show the code works on this layout, not on the real PDFs."""
from __future__ import annotations

import io
import textwrap

import httpx
from docx import Document

TOPIC = "HORIZON-CL3-2026-02-CS-ECCC-01"
CALL = "HORIZON-CL3-2026-02-CS-ECCC"


def pdf(pages: list[list]) -> bytes:
    """pages: lists of lines; a line is str, or (x, y, text, bold) for positioned text."""
    def esc(text):
        return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    objects = [b"", b"",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"]
    kids = []
    for page in pages:
        y, ops = 800, []
        for line in page:
            x, bold = 50, False
            if isinstance(line, tuple):
                x, at, text, bold = line
            else:
                at, text, y = y, line, y - 14
            if text:
                ops.append(f"BT /F{2 if bold else 1} 9 Tf 1 0 0 1 {x} {at} Tm ({esc(text)}) Tj ET")
        stream = "\n".join(ops).encode("cp1252")
        objects.append(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream))
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents %d 0 R "
                       b"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> >>" % len(objects))
        kids.append(len(objects))
    objects[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[1] = b"<< /Type /Pages /Count %d /Kids [%s] >>" % (
        len(kids), b" ".join(b"%d 0 R" % k for k in kids))
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, start)
    return bytes(out)


# ---- General Annexes -------------------------------------------------------

COLUMNS = (150, 290, 430)
HEADS = ("Excellence", "Impact", "Quality and efficiency of the")
RIA_CELLS = (
    [("Clarity and pertinence of the synthetic objectives of the work.", True),
     ("Soundness of the synthetic methodology that is used.", False)],
    [("Credibility of the synthetic pathways to the expected outcomes.", True),
     ("Suitability of the synthetic measures to exploit results.", False)],
    [("Quality and effectiveness of the synthetic work plan.", True),
     ("Capacity and role of each synthetic participant.", False)],
)


def annexes(overall: bool = True, half: bool = False) -> bytes:
    page = []
    y = 800

    def line(text, x=50, bold=False, step=14):
        nonlocal y
        page.append((x, y, text, bold))
        y -= step

    line("SYNTHETIC General Annexes for tests", bold=True)
    line("D. Award criteria", bold=True)
    line("Evaluation scores will be awarded for the criteria, and not for the aspects in the table.")
    line("Each criterion will be scored out of five.")
    if half:
        line("Half marks may be given.")
    y -= 8
    for x, head in zip(COLUMNS, HEADS):
        page.append((x, y, head, True))
    y -= 12
    page.append((COLUMNS[2], y, "implementation", True))
    y -= 20
    line("Research and innovation actions (RIA)", bold=True, step=18)
    wrapped = [[(textwrap.wrap(text, 28), bold) for text, bold in cell] for cell in RIA_CELLS]
    top = y
    for column, cell in enumerate(wrapped):
        at = top
        for parts, bold in cell:
            for i, part in enumerate(parts):
                page.append((COLUMNS[column], at, ("• " if i == 0 else "  ") + part, bold))
                at -= 11
            at -= 4
        y = min(y, at)
    y -= 20
    line("The threshold for individual criteria will be 3.")
    if overall:
        line("The overall threshold, applying to the sum of the three individual scores, will be 10.")
    line("For Innovation actions, to determine the ranking, the score for the criterion 'impact' will")
    line("be given a weight of 1.5.")
    line("For first-stage proposals the threshold for both individual criteria will be 4.")
    line("The overall threshold for the first stage will be set at 8 or 8.5.")
    line("The page limit of a full application is 40 pages, and 45 pages for lump sum topics.")
    line("Documents", bold=True)
    return pdf([["SYNTHETIC cover page"], page])


# ---- work programme ----------------------------------------------------------

def topic_block(ident: str, title: str, extra: str = "") -> list[str]:
    return [
        f"{ident}: {title}",
        "Call: SYNTHETIC cybersecurity call",
        "Specific conditions",
        "Type of Action",
        "Research and Innovation Action",
        "Expected EU contribution between EUR 3.00 and 4.00 million per synthetic project.",
        "The total indicative budget for the topic is EUR 20.00 million.",
        "Conditions: the General Annexes apply. Lump sum funding applies.",
        "Exception: the two highest ranked proposals under outcome a) are funded if they meet all",
        "thresholds.",
        "Expected Outcome:",
        "Synthetic projects will improve the resilience of fictional digital systems.",
        "Scope:",
        "Proposals should develop synthetic methods for testing fictional cryptography.",
        extra,
    ]


def work_programme() -> bytes:
    return pdf([[
        "SYNTHETIC Work Programme 2026-2027, Civil Security (test data)",
        f"Call - {CALL}",
        "Opening: 12 May 2026",
        "Deadline(s): 15 Sep 2026",
        "Other actions not subject to calls for proposals",
        *topic_block(TOPIC, "SYNTHETIC topic about post-quantum testing"),
        *topic_block(f"{CALL}-02", "SYNTHETIC second topic about secure software"),
    ]])


# ---- template and drafts -----------------------------------------------------

SECTIONS = [("1", "Excellence", None), ("1.1", "Objectives and ambition", "Describe the objectives."),
            ("1.2", "Methodology", "Describe and explain the overall methodology, including concepts and models."),
            ("2", "Impact", None), ("2.1", "Project's pathways towards impact", "Describe the pathways."),
            ("2.2", "Measures to maximise impact", "Describe the planned measures."),
            ("3", "Quality and efficiency of the implementation", None),
            ("3.1", "Work plan and resources", "Describe the work plan."),
            ("3.2", "Capacity of participants and consortium as a whole", "Describe the consortium.")]


def template_pdf() -> bytes:
    lines = ["SYNTHETIC Part B application form (test data)",
             "The proposal should not be longer than 40 pages, or 45 pages for lump sum topics."]
    for number, title, guidance in SECTIONS:
        lines.append(f"{number}. {title}" if "." not in number else f"{number} {title}")
        if guidance:
            lines.append(guidance)
        if number == "3.1":
            lines.append("Table 3.1a: List of work packages.")
    return pdf([lines])


def body(title: str) -> str:
    return (f"This synthetic text about {title.lower()} explains what the fictional team intends to do, why it "
            "matters for the invented users, how results will be measured, and which partner leads each "
            "activity during the thirty six months of the imaginary project.")


def draft_docx(skip: tuple = (), table: bool = True, extra: str = "") -> bytes:
    document = Document()
    document.add_paragraph("SYNTHETIC draft proposal for tests only.")
    for number, title, guidance in SECTIONS:
        if number in skip or number.split(".")[0] in skip:
            continue
        document.add_heading(f"{number} {title}", level=number.count(".") + 1)
        if guidance:
            document.add_paragraph(body(title))
        if number == "3.1" and table:
            document.add_paragraph("Table 3.1a: List of work packages")
            document.add_table(rows=2, cols=2).cell(0, 0).text = "WP1"
    if extra:
        document.add_paragraph(extra)
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


# ---- a fake europa.eu --------------------------------------------------------

def transport(annex: bytes | None = None, programme: bytes | None = None, template: bytes | None = None,
              seen: list | None = None) -> httpx.MockTransport:
    annex, programme, template = (annex or annexes()), (programme or work_programme()), (template or template_pdf())

    def handle(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if seen is not None:
            seen.append(url)
        if "general-annexes" in url:
            return httpx.Response(200, content=annex)
        if "wp-6-civil-security" in url:
            return httpx.Response(200, content=programme)
        if "/temp-form/af/" in url:
            return httpx.Response(200, content=template)
        return httpx.Response(404)

    return httpx.MockTransport(handle)
