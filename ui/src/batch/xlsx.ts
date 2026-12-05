/**
 * Minimal .xlsx reader and writer (an .xlsx file is a zip of XML parts; fflate does the zip).
 * Reader: the active worksheet as rows of cell strings (shared strings, inline strings, numbers, booleans).
 * Writer: one worksheet with a bold, frozen header row and wrapped text, readable by Excel and openpyxl.
 */
import { strFromU8, strToU8, unzipSync, zipSync } from "fflate";

export class XlsxError extends Error {}

const NS_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main";
const NS_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships";

// Small, dependency-free XML handling for the few SpreadsheetML parts we read (works in browsers and Node).
// Element names may carry a namespace prefix (e.g. <x:row>), which is ignored.
const P = "(?:[\\w.-]+:)?";

function decode(s: string): string {
  return s.replace(/&(#x[0-9a-f]+|#\d+|amp|lt|gt|quot|apos);/gi, (_, e: string) => {
    const k = e.toLowerCase();
    if (k === "amp") return "&";
    if (k === "lt") return "<";
    if (k === "gt") return ">";
    if (k === "quot") return '"';
    if (k === "apos") return "'";
    const code = k.startsWith("#x") ? parseInt(k.slice(2), 16) : parseInt(k.slice(1), 10);
    return Number.isFinite(code) ? String.fromCodePoint(code) : "";
  });
}

function attr(tag: string, name: string): string | null {
  const m = tag.match(new RegExp(`\\s(?:[\\w.-]+:)?${name}\\s*=\\s*("([^"]*)"|'([^']*)')`));
  return m ? decode(m[2] ?? m[3] ?? "") : null;
}

/** [openTag, innerXml] for each element `name` (self-closing elements give inner ""). */
function elements(xmlText: string, name: string): [string, string][] {
  const re = new RegExp(`<${P}${name}(?=[\\s/>])([^>]*?)(?:/>|>([\\s\\S]*?)</${P}${name}>)`, "g");
  const out: [string, string][] = [];
  for (const m of xmlText.matchAll(re)) out.push([m[1] ?? "", m[2] ?? ""]);
  return out;
}

/** Text of <t> runs, skipping phonetic runs (<rPh>), which are not part of the value. */
function runsText(inner: string): string {
  const noPhonetic = inner.replace(new RegExp(`<${P}rPh[\\s>][\\s\\S]*?</${P}rPh>`, "g"), "");
  return elements(noPhonetic, "t")
    .map(([, t]) => decode(t))
    .join("");
}

function colIndex(ref: string): number {
  const letters = ref.match(/^[A-Z]+/i)?.[0].toUpperCase() ?? "A";
  let n = 0;
  for (const ch of letters) n = n * 26 + (ch.charCodeAt(0) - 64);
  return n - 1;
}

/** Rows of the active worksheet; missing cells are "". */
export function readXlsxRows(data: ArrayBuffer | Uint8Array): string[][] {
  let files: Record<string, Uint8Array>;
  try {
    files = unzipSync(data instanceof Uint8Array ? data : new Uint8Array(data));
  } catch {
    throw new XlsxError("the file is not a valid .xlsx workbook (could not unzip it)");
  }
  const get = (path: string) => (files[path] ? strFromU8(files[path]) : null);
  const wb = get("xl/workbook.xml");
  if (!wb) throw new XlsxError("the file is not an Excel workbook (xl/workbook.xml missing)");

  const sheets = elements(wb, "sheet").map(([tag]) => tag);
  if (!sheets.length) throw new XlsxError("the workbook has no worksheets");
  const view = elements(wb, "workbookView")[0]?.[0];
  const activeTab = Number((view && attr(view, "activeTab")) ?? 0) || 0;
  const sheet = sheets[Math.min(Math.max(activeTab, 0), sheets.length - 1)];
  const rid = attr(sheet, "id"); // r:id

  let target = "worksheets/sheet1.xml";
  const rels = get("xl/_rels/workbook.xml.rels");
  if (rels && rid) {
    const rel = elements(rels, "Relationship").find(([tag]) => attr(tag, "Id") === rid);
    const t = rel && attr(rel[0], "Target");
    if (t) target = t;
  }
  const sheetPath = target.startsWith("/") ? target.slice(1) : `xl/${target.replace(/^\.\//, "")}`;
  const sheetXml = get(sheetPath);
  if (!sheetXml) throw new XlsxError(`worksheet ${sheetPath} is missing`);

  const sst = get("xl/sharedStrings.xml");
  const shared = sst ? elements(sst, "si").map(([, inner]) => runsText(inner)) : [];

  const rows: string[][] = [];
  for (const [rowTag, rowInner] of elements(sheetXml, "row")) {
    const rIndex = Number(attr(rowTag, "r") ?? rows.length + 1) - 1;
    const cells: string[] = [];
    let next = 0;
    for (const [cTag, cInner] of elements(rowInner, "c")) {
      const ref = attr(cTag, "r");
      const ci = ref ? colIndex(ref) : next;
      next = ci + 1;
      const type = attr(cTag, "t");
      const v = decode(elements(cInner, "v")[0]?.[1] ?? "");
      let value: string;
      if (type === "s") value = shared[Number(v)] ?? "";
      else if (type === "inlineStr") value = runsText(elements(cInner, "is")[0]?.[1] ?? "");
      else if (type === "b") value = v === "1" ? "TRUE" : "FALSE";
      else value = v; // n, str, e, or untyped
      cells[ci] = value;
    }
    for (let i = 0; i < cells.length; i++) cells[i] ??= "";
    while (rows.length < rIndex) rows.push([]); // keep blank rows so row numbers match the sheet
    rows[rIndex] = cells;
  }
  return rows;
}

// ---------- writer ----------

// characters XML 1.0 does not allow
// eslint-disable-next-line no-control-regex
const INVALID_XML = /[\u0000-\u0008\u000B\u000C\u000E-\u001F￾￿]/g;
const esc = (s: string) =>
  s.replace(INVALID_XML, "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

function colName(i: number): string {
  let s = "";
  for (let n = i + 1; n > 0; n = Math.floor((n - 1) / 26)) s = String.fromCharCode(65 + ((n - 1) % 26)) + s;
  return s;
}

export type Cell = string | number | null | undefined;

/** Builds an .xlsx file. Strings go in as inline strings (no shared-string table needed). */
export function writeXlsx(rows: Cell[][], sheetName = "Sheet1", colWidths: number[] = []): Uint8Array {
  const sheetRows = rows
    .map((row, r) => {
      const cells = row
        .map((v, c) => {
          if (v === null || v === undefined || v === "") return "";
          const ref = `${colName(c)}${r + 1}`;
          const style = r === 0 ? ' s="1"' : ' s="2"';
          if (typeof v === "number" && Number.isFinite(v)) return `<c r="${ref}"${style}><v>${v}</v></c>`;
          return `<c r="${ref}"${style} t="inlineStr"><is><t xml:space="preserve">${esc(String(v))}</t></is></c>`;
        })
        .join("");
      return `<row r="${r + 1}">${cells}</row>`;
    })
    .join("");
  const cols = colWidths.length
    ? `<cols>${colWidths.map((w, i) => `<col min="${i + 1}" max="${i + 1}" width="${w}" customWidth="1"/>`).join("")}</cols>`
    : "";
  const sheet =
    `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>` +
    `<worksheet xmlns="${NS_MAIN}" xmlns:r="${NS_REL}">` +
    `<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>` +
    `${cols}<sheetData>${sheetRows}</sheetData></worksheet>`;
  const styles =
    `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>` +
    `<styleSheet xmlns="${NS_MAIN}">` +
    `<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>` +
    `<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>` +
    `<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>` +
    `<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>` +
    `<cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>` +
    `<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>` +
    `<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf></cellXfs>` +
    `<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>`;
  const files: Record<string, Uint8Array> = {
    "[Content_Types].xml": strToU8(
      `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>` +
        `<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">` +
        `<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>` +
        `<Default Extension="xml" ContentType="application/xml"/>` +
        `<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>` +
        `<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>` +
        `<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>` +
        `</Types>`,
    ),
    "_rels/.rels": strToU8(
      `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>` +
        `<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">` +
        `<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>` +
        `</Relationships>`,
    ),
    "xl/workbook.xml": strToU8(
      `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>` +
        `<workbook xmlns="${NS_MAIN}" xmlns:r="${NS_REL}"><sheets><sheet name="${esc(sheetName.slice(0, 31))}" sheetId="1" r:id="rId1"/></sheets></workbook>`,
    ),
    "xl/_rels/workbook.xml.rels": strToU8(
      `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>` +
        `<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">` +
        `<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>` +
        `<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>` +
        `</Relationships>`,
    ),
    "xl/worksheets/sheet1.xml": strToU8(sheet),
    "xl/styles.xml": strToU8(styles),
  };
  return zipSync(files, { level: 6 });
}
