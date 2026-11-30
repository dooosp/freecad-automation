"""Create small, interoperable synthetic supplier workbooks using the Python standard library."""

from io import BytesIO
from xml.etree.ElementTree import Element, SubElement, tostring
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
DOC = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
REL = "http://schemas.openxmlformats.org/package/2006/relationships"
CT = "http://schemas.openxmlformats.org/package/2006/content-types"
MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml."


def make_workbook(sheets, *, shared=(), table_formula=None):
    files = {}
    workbook = Element("workbook", {"xmlns": NS, "xmlns:r": DOC})
    tab_list = SubElement(workbook, "sheets")
    links = Element("Relationships", xmlns=REL)
    package_links = Element("Relationships", xmlns=REL)
    SubElement(package_links, "Relationship", Id="book", Type=DOC + "/officeDocument", Target="xl/workbook.xml")
    types = Element("Types", xmlns=CT)
    SubElement(types, "Default", Extension="rels", ContentType="application/vnd.openxmlformats-package.relationships+xml")
    SubElement(types, "Default", Extension="xml", ContentType="application/xml")
    SubElement(types, "Override", PartName="/xl/workbook.xml", ContentType=MIME + "sheet.main+xml")
    for index, (title, rows, ranges) in enumerate(sheets, 1):
        member = f"worksheets/sheet{index}.xml"
        SubElement(tab_list, "sheet", {"name": title, "sheetId": str(index), "r:id": f"s{index}"})
        SubElement(links, "Relationship", Id=f"s{index}", Type=DOC + "/worksheet", Target=member)
        SubElement(types, "Override", PartName="/xl/" + member, ContentType=MIME + "worksheet+xml")
        sheet = Element("worksheet", xmlns=NS)
        data = SubElement(sheet, "sheetData")
        for number, cells in sorted(rows.items()):
            row = SubElement(data, "row", r=str(number))
            for col, value in cells.items():
                cell = SubElement(row, "c", r=f"{col}{number}")
                if isinstance(value, str):
                    cell.set("t", "inlineStr")
                    SubElement(SubElement(cell, "is"), "t").text = value
                else:
                    kind, raw, *extra = value
                    if kind == "formula":
                        SubElement(cell, "f").text = raw
                        SubElement(cell, "v").text = extra[0]
                    else:
                        cell.set("t", kind)
                        if extra:
                            cell.set("s", extra[0])
                        SubElement(cell, "v").text = raw
        if ranges:
            merges = SubElement(sheet, "mergeCells", count=str(len(ranges)))
            for ref in ranges:
                SubElement(merges, "mergeCell", ref=ref)
        if table_formula is not None and index == 1:
            sheet.set("xmlns:r", DOC)
            SubElement(SubElement(sheet, "tableParts", count="1"), "tablePart", {"r:id": "table"})
            table_links = Element("Relationships", xmlns=REL)
            SubElement(table_links, "Relationship", Id="table", Type=DOC + "/table", Target="../tables/t1.xml")
            table = Element("table", xmlns=NS, id="1", name="Measurements", displayName="Measurements", ref="F3:F8")
            column = SubElement(SubElement(table, "tableColumns", count="1"), "tableColumn", id="1", name="Reading")
            if table_formula:
                SubElement(column, "calculatedColumnFormula").text = table_formula
            files.update({"xl/worksheets/_rels/sheet1.xml.rels": table_links, "xl/tables/t1.xml": table})
            SubElement(types, "Override", PartName="/xl/tables/t1.xml", ContentType=MIME + "table+xml")
        files["xl/" + member] = sheet
    if shared:
        SubElement(links, "Relationship", Id="strings", Type=DOC + "/sharedStrings", Target="sharedStrings.xml")
        SubElement(types, "Override", PartName="/xl/sharedStrings.xml", ContentType=MIME + "sharedStrings+xml")
        strings = Element("sst", xmlns=NS)
        for value in shared:
            si = SubElement(strings, "si")
            if isinstance(value, str):
                SubElement(si, "t").text = value
            else:
                for run in value:
                    SubElement(SubElement(si, "r"), "t").text = run
        files["xl/sharedStrings.xml"] = strings
    styles = Element("styleSheet", xmlns=NS)
    SubElement(SubElement(styles, "numFmts", count="1"), "numFmt", numFmtId="164", formatCode="General")
    bases = SubElement(styles, "cellStyleXfs", count="2")
    for fmt in ("0", "14"):
        SubElement(bases, "xf", numFmtId=fmt)
    xfs = SubElement(styles, "cellXfs", count="5")
    for fmt in ("0", "2", "14", "164"):  # General, two visible decimals, date, LibreOffice's custom General
        SubElement(xfs, "xf", numFmtId=fmt)
    SubElement(xfs, "xf", xfId="1")  # inherited date format
    SubElement(links, "Relationship", Id="styles", Type=DOC + "/styles", Target="styles.xml")
    SubElement(types, "Override", PartName="/xl/styles.xml", ContentType=MIME + "styles+xml")
    files.update({"[Content_Types].xml": types, "_rels/.rels": package_links,
                  "xl/workbook.xml": workbook, "xl/_rels/workbook.xml.rels": links, "xl/styles.xml": styles})
    out = BytesIO()
    with ZipFile(out, "w", compression=ZIP_DEFLATED) as archive:
        for name, part in files.items():
            member = ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))
            member.compress_type = ZIP_DEFLATED
            archive.writestr(member, tostring(part, encoding="utf-8", xml_declaration=True))
    return out.getvalue()
