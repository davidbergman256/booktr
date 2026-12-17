"""Generate FA14 variants: dynamic XFA "Please wait..." shells (LiveCycle Designer style).

The only static page content is Adobe's placeholder message; the real document
(a library / government e-form with instructions prose) lives in the XFA
template packet (draw <text> and <exData contentType="text/html"> rich text),
with filled answers in the datasets packet.

  a: 1-page shell, interlibrary-loan request form (AcroForm /XFA array, /NeedsRendering true)
  b: 1-page shell, 4-page benefits guidance booklet (long rich-text prose) + datasets
  c: like b but XFA as a single stream and no /NeedsRendering (older Designer 7 output)

Run: toolsvenv/bin/python make_pdf.py
"""
from __future__ import annotations

from pathlib import Path

import pikepdf
from pikepdf import Array, Dictionary, Name, String

HERE = Path(__file__).resolve().parent

PLACEHOLDER = [
    (14, "Please wait... "),
    (0, ""),
    (10, "If this message is not eventually replaced by the proper contents of the document, your PDF "),
    (10, "viewer may not be able to display this type of document. "),
    (0, ""),
    (10, "You can upgrade to the latest version of Adobe Reader for Windows\xae, Mac, or Linux\xae by "),
    (10, "visiting  http://www.adobe.com/go/reader_download. "),
    (0, ""),
    (10, "For more information on Adobe Reader, visit  http://www.adobe.com/go/acrreader. "),
    (0, ""),
    (8, "Windows is either a registered trademark or a trademark of Microsoft Corporation in the United States and/or other "),
    (8, "countries. Mac is a trademark of Apple Inc., registered in the United States and other countries. Linux is the registered "),
    (8, "trademark of Linus Torvalds in the U.S. and other countries."),
]


def shell_content() -> bytes:
    out = ["BT", "/F1 1 Tf"]
    y = 750
    for size, line in PLACEHOLDER:
        if not size:
            y -= 12
            continue
        esc = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        out.append(f"{size} 0 0 {size} 20 {y} Tm")
        out.append(f"({esc}) Tj")
        y -= size + 4
    out.append("ET")
    return "\n".join(out).encode("latin-1")


def xhtml(paras: list[str]) -> str:
    body = "".join(f'<p style="margin-bottom:6pt">{p}</p>' for p in paras)
    return ('<exData contentType="text/html"><body xmlns="http://www.w3.org/1999/xhtml" '
            'xmlns:xfa="http://www.xfa.org/schema/xfa-data/1.0/">' + body + '</body></exData>')


def draw(name: str, y: float, paras: list[str], size: float = 10, h: float | None = None, bold=False) -> str:
    h = h or 6 + 5 * len(" ".join(paras)) / 95 * 1.0 * size / 2
    weight = ' weight="bold"' if bold else ""
    if len(paras) == 1 and not bold:
        value = f"<text>{paras[0]}</text>"
    elif bold:
        value = f"<text>{paras[0]}</text>"
    else:
        value = xhtml(paras)
    return (f'<draw name="{name}" x="0.5in" y="{y:.2f}mm" w="7.5in" minH="{h:.1f}mm">'
            f'<ui><textEdit/></ui><value>{value}</value>'
            f'<font typeface="Myriad Pro" size="{size}pt"{weight}/>'
            '<para spaceAbove="2pt"/></draw>')


def field(name: str, y: float, caption: str, multiline=False) -> str:
    ui = '<textEdit multiLine="1"/>' if multiline else "<textEdit/>"
    h = "30mm" if multiline else "9mm"
    return (f'<field name="{name}" x="0.5in" y="{y:.2f}mm" w="7.5in" h="{h}"><ui>{ui}</ui>'
            f'<caption reserve="45mm"><value><text>{caption}</text></value></caption>'
            '<font typeface="Myriad Pro" size="10pt"/></field>')


def template(pages: list[list[str]]) -> str:
    subs = []
    for n, items in enumerate(pages):
        subs.append(f'<subform name="page{n + 1}" layout="tb" w="8.5in"><breakBefore targetType="pageArea"/>'
                    + "".join(items) + "</subform>")
    return ('<template xmlns="http://www.xfa.org/schema/xfa-template/2.8/">'
            '<subform name="form1" layout="tb" locale="en_US" restoreState="auto">'
            '<pageSet><pageArea name="Page1" id="Page1"><contentArea x="0.25in" y="0.25in" w="8in" h="10.5in"/>'
            '<medium stock="letter" short="8.5in" long="11in"/></pageArea></pageSet>'
            + "".join(subs) + "</subform></template>")


def datasets(values: dict[str, str]) -> str:
    inner = "".join(f"<{k}>{v}</{k}>" for k, v in values.items())
    return ('<xfa:datasets xmlns:xfa="http://www.xfa.org/schema/xfa-data/1.0/"><xfa:data>'
            f'<form1>{inner}</form1></xfa:data></xfa:datasets>')


CONFIG = ('<config xmlns="http://www.xfa.org/schema/xci/2.8/"><present><pdf><version>1.7</version>'
          '<adobeExtensionLevel>3</adobeExtensionLevel><renderPolicy>client</renderPolicy>'
          '<scriptModel>XFA</scriptModel><interactive>1</interactive></pdf>'
          '<common><data><xsl><uri/></xsl><outputXSL><uri/></outputXSL></data></common></present>'
          '<acrobat><acrobat7><dynamicRender>required</dynamicRender></acrobat7></acrobat></config>')

PREAMBLE = ('<?xml version="1.0" encoding="UTF-8"?><?xfa generator="AdobeLiveCycleDesignerES_V8.2.1.4029.1.523496" APIVersion="2.8.9029.0"?>'
            '<xdp:xdp xmlns:xdp="http://ns.adobe.com/xdp/" timeStamp="2011-03-14T15:22:07Z" uuid="3c2b6e3a-9d1f-4f37-a6e2-5d8a1b7f0c44">')
POSTAMBLE = "</xdp:xdp>"


ILL_PAGES = [[
    draw("title", 10, ["Riverside County Library System: Interlibrary Loan Request"], 16, 10, bold=True),
    draw("intro", 24, [
        "Use this form to borrow a book, a journal article or a microfilm reel that is not held by any branch "
        "of the Riverside County Library System. Our staff will search the shared catalogue of partner libraries "
        "and place the request on your behalf.",
        "Requests are normally filled within two to three weeks. You will receive a telephone call or an e-mail "
        "message when the item arrives at your chosen pickup branch, and it will be held for seven days.",
        "There is no charge for most loans. Some lending libraries ask for a fee to cover postage; we will always "
        "contact you before accepting a fee, and you may cancel the request at that point.",
    ], 10, 48),
    field("PatronName", 78, "Name of library card holder"),
    field("CardNumber", 90, "Library card number"),
    field("ItemTitle", 102, "Title of the book or article"),
    field("ItemAuthor", 114, "Author or editor"),
    field("Notes", 126, "Additional notes for our staff", multiline=True),
    draw("privacy", 160, [
        "Your personal details are used only to process this request and are deleted from our records ninety days "
        "after the item is returned. Partner libraries see only the title you requested and the name of our branch.",
        "Please print the completed form and hand it to the librarian at the information desk, or submit it "
        "electronically with the button at the bottom of this page.",
    ], 9, 26),
]]
ILL_DATA = {"page1": "<PatronName>Margaret Ellison</PatronName><CardNumber>21837004415592</CardNumber>"
                     "<ItemTitle>A History of the Lighthouses of the Pacific Coast</ItemTitle>"
                     "<ItemAuthor>Theodore Whitcombe</ItemAuthor>"
                     "<Notes>I would prefer the hardcover edition with the original photographs; a photocopy of the "
                     "chapter about the Point Arena lighthouse would also be acceptable.</Notes>"}


GUIDE_PAGES = [
    [
        draw("title", 10, ["Understanding Your Winter Heating Assistance Benefits"], 18, 12, bold=True),
        draw("sub", 24, ["A guide for households, caregivers and volunteers"], 12, 8),
        draw("p1", 36, [
            "This booklet explains how the winter heating assistance programme works, who may apply, and what "
            "happens after an application has been received by the regional office. Please read it carefully "
            "before you fill in the application form at the end of the booklet.",
            "The programme helps households with low or fixed incomes pay part of their heating bills between "
            "November and March. Payments are sent directly to the energy supplier and appear as a credit on "
            "the next bill, so you do not need to do anything with the money yourself.",
            "Households that heat with wood, coal or bottled gas can also receive help. In that case the payment "
            "is made by cheque to the person named on the application, and receipts must be kept for one year.",
        ], 10, 70),
    ],
    [
        draw("h2", 10, ["Who may apply"], 13, 8, bold=True),
        draw("p2", 20, [
            "Any adult who is responsible for paying the heating costs of a home in the county may apply, whether "
            "the home is owned or rented. Lodgers who pay a single combined rent that includes heating should ask "
            "their landlord to apply on behalf of the whole building.",
            "Income limits depend on the number of people living in the household. Pensions, wages, child support "
            "and unemployment benefits all count as income; student grants and one-time gifts from relatives do not.",
            "If someone in your household is over seventy years old, is younger than five years old, or relies on "
            "electrical medical equipment, your application will be treated as a priority and processed first.",
        ], 10, 70),
    ],
    [
        draw("h3", 10, ["What happens after you apply"], 13, 8, bold=True),
        draw("p3", 20, [
            "A caseworker will check the documents you sent and may telephone you to ask about anything that is "
            "unclear. Most decisions are made within thirty days. You will receive a letter that states the amount "
            "of the benefit and the date on which the first payment will reach your supplier.",
            "If your application is refused, the letter will explain the reason. You have the right to ask for the "
            "decision to be reviewed by a different caseworker within sixty days of the date printed on the letter.",
            "Volunteers at the community centre on Maple Street can help you gather documents, fill in the form, or "
            "write a request for review. Their help is free of charge and completely confidential.",
        ], 10, 70),
    ],
    [
        draw("h4", 10, ["Application form"], 13, 8, bold=True),
        field("ApplicantName", 22, "Full name of applicant"),
        field("Address", 34, "Address of the heated home"),
        field("Household", 46, "Number of people in household"),
        field("Statement", 58, "Explain any special circumstances", multiline=True),
        draw("decl", 96, [
            "I declare that the information on this form is true and complete to the best of my knowledge, and I "
            "understand that the office may contact my energy supplier to confirm the account details.",
        ], 9, 14),
    ],
]
GUIDE_DATA = {"page4": "<ApplicantName>Harold Pemberton</ApplicantName><Address>14 Orchard Lane, Millbrook</Address>"
                       "<Household>3</Household><Statement>My wife uses an oxygen concentrator at night, and our "
                       "boiler broke down twice last winter.</Statement>"}


def build(path: Path, pages, data, title: str, as_array=True, needs_rendering=True):
    pdf = pikepdf.new()
    font = pdf.make_indirect(Dictionary(Type=Name.Font, Subtype=Name.Type1, BaseFont=Name.Helvetica,
                                        Encoding=Name.WinAnsiEncoding))
    pdf.pages.append(pikepdf.Page(Dictionary(Type=Name.Page, MediaBox=Array([0, 0, 612, 792]),
                                             Resources=Dictionary(Font=Dictionary(F1=font)),
                                             Contents=pdf.make_stream(shell_content()))))
    packets = [("preamble", PREAMBLE), ("config", CONFIG), ("template", template(pages)),
               ("localeSet", '<localeSet xmlns="http://www.xfa.org/schema/xfa-locale-set/2.7/"/>'),
               ("datasets", datasets(data)), ("xmpmeta", '<x:xmpmeta xmlns:x="adobe:ns:meta/"/>'),
               ("postamble", POSTAMBLE)]
    if as_array:
        xfa = Array()
        for name, text in packets:
            xfa.append(String(name))
            xfa.append(pdf.make_stream(text.encode("utf-8")))
    else:
        xfa = pdf.make_stream("".join(t for _, t in packets).encode("utf-8"))
    pdf.Root.AcroForm = Dictionary(Fields=Array(), XFA=xfa,
                                   DA=String("/Helv 0 Tf 0 g "),
                                   DR=Dictionary(Font=Dictionary(Helv=font)))
    if needs_rendering:
        pdf.Root.NeedsRendering = True
    pdf.Root.Extensions = Dictionary(ADBE=Dictionary(BaseVersion=Name("/1.7"), ExtensionLevel=3))
    with pdf.open_metadata(set_pikepdf_as_editor=False) as meta:
        meta["dc:title"] = title
        meta["xmp:CreatorTool"] = "Adobe LiveCycle Designer ES 8.2"
        meta["pdf:Producer"] = "Adobe LiveCycle Designer ES 8.2"
    pdf.docinfo[Name.Title] = title
    pdf.docinfo[Name.Creator] = "Adobe LiveCycle Designer ES 8.2"
    pdf.docinfo[Name.Producer] = "Adobe LiveCycle Designer ES 8.2"
    pdf.save(path, min_version="1.7")


if __name__ == "__main__":
    build(HERE / "xfa-shell-ill-request.pdf", ILL_PAGES, ILL_DATA, "Interlibrary Loan Request")
    build(HERE / "xfa-shell-heating-guide.pdf", GUIDE_PAGES, GUIDE_DATA, "Winter Heating Assistance Guide")
    build(HERE / "xfa-shell-heating-guide-stream.pdf", GUIDE_PAGES, GUIDE_DATA, "Winter Heating Assistance Guide",
          as_array=False, needs_rendering=False)
