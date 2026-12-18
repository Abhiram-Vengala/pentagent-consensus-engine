"""SYNTHETIC stand-ins for the compatibility tests. The quoted template sentences for 3.1g, 3.1h and 2.3
follow the wording supplied for this work; everything else is invented."""
from __future__ import annotations

import io

from docx import Document

Q_SUBCONTRACT = ("For each participant describe and justify the tasks to be subcontracted "
                 "(please note that core tasks of the project should not be sub-contracted).")
Q_EQUIPMENT = ("Please provide details on the need for equipment costs if they exceed 15% of the personnel "
               "costs for that participant.")

# (number, title, page hint, instruction)
RIA = [
    ("1", "Excellence", "", ""),
    ("1.1", "Objectives and ambition", "[e.g. 4 pages]", "Describe the objectives and the ambition."),
    ("1.2", "Methodology", "[e.g. 14 pages]", "Describe the methodology, including models where relevant."),
    ("2", "Impact", "", ""),
    ("2.1", "Project's pathways towards impact", "[e.g. 3 pages]", "Describe the pathways to impact."),
    ("2.2", "Measures to maximise impact - Dissemination, exploitation and communication",
     "[e.g. 3 pages, excluding section 2.3]", "Describe the planned measures."),
    ("2.3", "Summary", "(OPTIONAL– Please remove this section if not used)", "Summarise the key elements."),
    ("3", "Quality and efficiency of the implementation", "", ""),
    ("3.1", "Work plan and resources", "[e.g. 12 pages (17 pages for topics using lump sum funding) – including tables]",
     "Describe the work plan."),
    ("3.2", "Capacity of participants and consortium as a whole", "[e.g. 3 pages]", "Describe the consortium."),
]
TABLES = [("3.1a", "List of work packages", ""), ("3.1b", "Work package description", ""),
          ("3.1c", "List of Deliverables", ""), ("3.1d", "List of milestones", ""),
          ("3.1e", "Critical risks for implementation", ""), ("3.1f", "Summary of staff effort", ""),
          ("3.1g", "Subcontracting costs items", Q_SUBCONTRACT),
          ("3.1h", "Purchase costs items for equipment", Q_EQUIPMENT)]


def _save(document) -> bytes:
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


def template_docx(sections=RIA, tables=TABLES, after="3.1") -> bytes:
    d = Document()
    d.add_paragraph("SYNTHETIC application form. The proposal should not be longer than 45 pages.")
    for number, title, hint, instruction in sections:
        d.add_heading(f"{number} {title} {hint}".strip(), level=number.count(".") + 1)
        if instruction:
            d.add_paragraph(instruction)
        if number == after:
            for label, caption, note in tables:
                if note:
                    d.add_paragraph(note)
                d.add_paragraph(f"Table {label}: {caption}")
    return _save(d)


# a second, differently shaped template: five top-level parts, other numbering and wording
OTHER = [("1", "Vision of the action", "", "State the vision."),
         ("2", "State of the art", "", "Summarise the field."),
         ("3", "Approach", "", ""),
         ("3.1", "Technical plan", "[max 6 pages]", "Set out the plan."),
         ("3.2", "Ethics self-assessment", "", "Complete this section only if your proposal involves human data."),
         ("4", "Benefits", "", "Explain the benefits."),
         ("5", "Consortium", "", "Present the partners.")]
OTHER_TABLES = [("4.1", "Expected benefits and indicators", ""),
                ("4.2", "Clinical study overview", "Where relevant, complete the table below.")]


def body(title: str) -> str:
    return (f"This invented text about {title.lower()} explains what the fictional team intends to do, why it "
            "matters for the made-up users, how results will be measured and which partner leads each task "
            "during the thirty six months of the imaginary project.")


# ---- a small PDF writer with font sizes (no PDF library is installed) ------------------------------

def pdf(pages: list[list[tuple]]) -> bytes:
    """pages of (x, y, size, bold, text)."""
    def esc(text):
        return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    objects = [b"", b"",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"]
    kids = []
    for page in pages:
        ops = [f"BT /F{2 if bold else 1} {size} Tf 1 0 0 1 {x} {y} Tm ({esc(text)}) Tj ET"
               for x, y, size, bold, text in page]
        stream = "\n".join(ops).encode("cp1252")
        objects.append(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream))
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents %d 0 R "
                       b"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> >>" % len(objects))
        kids.append(len(objects))
    objects[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[1] = b"<< /Type /Pages /Count %d /Kids [%s] >>" % (len(kids), b" ".join(b"%d 0 R" % k for k in kids))
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for number, content in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, content)
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, start)
    return bytes(out)


def presec_like(tables=("3.1a", "3.1b", "3.1c", "3.1d", "3.1e", "3.1f"), skip=()) -> bytes:
    """A draft with the traps of a real one: run-in headings, footnotes, a repeating header and footer,
    numbered list items, its own sub-numbering and a table label glued to the line above."""
    pages: list[list[tuple]] = []
    y = 0

    def page():
        nonlocal y
        pages.append([(50, 815, 9, False, "SYNTHETIC proposal - running header"),
                      (290, 30, 9, False, str(len(pages) + 1))])
        y = 780

    def line(text, bold=False, size=11, x=50, step=16):
        nonlocal y
        if y < 140:
            page()
        pages[-1].append((x, y, size, bold, text))
        y -= step

    def prose(title):
        words = body(title).split()
        for i in range(0, len(words), 12):
            line(" ".join(words[i:i + 12]))

    def run_in(lead, rest):
        nonlocal y
        line(lead, bold=True, step=0)
        line(rest, x=50 + int(len(lead) * 6.3))

    page()
    if "1" not in skip:
        run_in("1. Excellence:", "1.a. Background: a made-up rise in")
        prose("excellence")
        pages[-1].append((50, 90, 8, False, "7 European Commission. Seal of Excellence awarded to the project."))
        pages[-1].append((50, 78, 8, False, "8 Doe, J. et al. A synthetic study. Journal of Tests, 2024."))
    page()
    line("1.1 Objectives and ambition", bold=True)
    prose("objectives")
    line("1. Enhanced security", bold=True)
    prose("enhanced security")
    line("2. Secure and trusted chip", size=11)
    line("1.2 Methodology", bold=True)
    run_in("1.2.1 Scientific approach:", "the method is")
    prose("methodology")
    line("2. Impact", bold=True)
    run_in("2.1 Project's pathways towards impact:", "The work is made to")
    prose("pathways")
    line("2.2 Measures to maximise impact - Dissemination, exploitation and communication", bold=True)
    prose("measures")
    line("3. Quality and efficiency of the implementation", bold=True)
    line("3.1 Work plan and resources", bold=True)
    prose("work plan")
    captions = dict((label, caption) for label, caption, _ in TABLES)
    for label in tables:
        if label == "3.1b":
            line(f"Total Person Months 120.0 3.1b. {captions[label]}:", bold=True)
        else:
            line(f"Table {label}: {captions[label]}", bold=True)
        line("A synthetic row of the table with a few words in it.")
    line("3.2 Capacity of participants and consortium as a whole", bold=True)
    prose("capacity")
    return pdf(pages)
