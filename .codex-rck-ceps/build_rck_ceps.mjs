import fs from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { SpreadsheetFile, Workbook } from "@oai/artifact-tool";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const projectDir = path.resolve(__dirname, "..");
const outputDir = path.join(projectDir, "outputs");
const outputPath = path.join(outputDir, "rck_ceps_normalizados.xlsx");

const rawInput = `
Faixa de CEP
Grande Sao Paulo (06000 a 09999)
Faixas de CEP de Sao Paulo Litoral (11000 a 11999)
Faixas de CEP de Sao Paulo Interior (12000 a 19999)
A faixa de CEP do interior de Sao Paulo vai de 12000 a 19999. (Nao contem as cidades do interior)
13465 a 13479
13465 a 13479
07400 a 07499
12940 a 12954
12940 a 12954
06400 a 06499
17000 a 17119
17000 a 17119
11250
12955
12955
12900 a 12929
12900 a 12929
13315 a 13319
13315 a 13319
12280 a 12299
12280 a 12299
07700 a 07749
07750 a 07759
11950
13000 a 13139
13000 a 13139
13230 a 13239
13230 a 13239
11990 a 11995
13360
13360
11660 a 11679
06300 a 06399
13515 a 13517
13515 a 13517
06700 a 06729
12700 a 12759
12700 a 12759
11500 a 11599
12530 a 12540
12530 a 12540
11960 a 11980
13350 a 13355
13350 a 13355
06800 a 06849
06900 a 06999
07900 a 07999
07800 a 07870
08900 a 08999
12500 a 12524
12500 a 12524
11400 a 11499
07000 a 07399
13183 a 13189
13183 a 13189
11920
11925
11630 a 11650
13330 a 13349
13330 a 13349
11740
06850 a 06899
06650 a 06699
11760 a 11770
13250 a 13259
13250 a 13259
13300 a 13312
13300 a 13312
13295
13295
12300 a 12349
12300 a 12349
11940
06600 a 06649
07760 a 07769
13200 a 13219
13200 a 13219
11800
12130
12130
12760 a 12770
12760 a 12770
13480 a 13489
13480 a 13489
12600 a 12614
12600 a 12614
13290
13290
07600 a 07699
11850 a 11870
13380
13380
11730 a 11730
13260
13260
12180 a 12190
12180 a 12190
12960
12960
06000 a 06299
11930
11790
11750
12400 a 12449
12400 a 12449
12970 a 12975
12970 a 12975
13400 a 13431
13400 a 13431
07770 a 07799
11700 a 11729
13370
13370
11900
13500 a 13509
13500 a 13509
13390
13390
13440
13440
13320 a 13329
13320 a 13329
13450 a 13459
13450 a 13459
07500 a 07599
06500 a 06549
12450 a 12450
12450 a 12450
11000 a 11249
12200 a 12249
12200 a 12249
12140
12140
11600 a 11620
11300 a 11399
11910
18000 a 18109
18000 a 18109
13170 a 13182
13170 a 13182
06750 a 06799
12000 a 12119
12000 a 12119
12120
12120
11680 a 11690
13270 a 13279
13270 a 13279
06730 a 06749
13220 a 13229
13220 a 13229
13280
13280
`;

function normalizeEndpoint(value, isEnd) {
  const digits = String(value).replace(/\D/g, "");
  if (!digits) return { ok: false, value: "", note: "Sem digitos" };

  if (digits.length <= 5) {
    const prefix = digits.padStart(5, "0");
    return {
      ok: true,
      value: `${prefix}${isEnd ? "999" : "000"}`,
      prefix,
      note: "Prefixo convertido para faixa completa",
    };
  }

  if (digits.length <= 8) {
    const cep = digits.padStart(8, "0");
    return {
      ok: true,
      value: cep,
      prefix: cep.slice(0, 5),
      note: digits.length < 8 ? "CEP completo preenchido com zero a esquerda" : "CEP completo",
    };
  }

  return { ok: false, value: digits, note: "Mais de 8 digitos" };
}

function parseCoverageLine(line, index) {
  const rangeMatch = line.match(/^(\d{1,8})\s*a\s*(\d{1,8})$/i);
  const singleMatch = line.match(/^(\d{1,8})$/);
  if (!rangeMatch && !singleMatch) return null;

  const rawStart = rangeMatch ? rangeMatch[1] : singleMatch[1];
  const rawEnd = rangeMatch ? rangeMatch[2] : singleMatch[1];
  const start = normalizeEndpoint(rawStart, false);
  const end = normalizeEndpoint(rawEnd, true);
  const valid = start.ok && end.ok && start.value <= end.value;

  return {
    sourceOrder: index + 1,
    raw: line,
    rawStart,
    rawEnd,
    cepStart: start.value,
    cepEnd: end.value,
    prefixStart: start.prefix ?? "",
    prefixEnd: end.prefix ?? "",
    region: regionForPrefix(start.prefix ?? ""),
    status: valid ? "VALIDO" : "INVALIDO",
    note: valid ? "Normalizado para 8 digitos" : `${start.note}; ${end.note}`,
  };
}

function regionForPrefix(prefix) {
  const n = Number(prefix);
  if (Number.isNaN(n)) return "";
  if (n >= 6000 && n <= 9999) return "Grande Sao Paulo";
  if (n >= 11000 && n <= 11999) return "Litoral SP";
  if (n >= 12000 && n <= 19999) return "Interior SP";
  if (n >= 1000 && n <= 5999) return "Sao Paulo Capital";
  return "Fora do recorte SP";
}

function formatCep(cep) {
  return cep ? `${cep.slice(0, 5)}-${cep.slice(5)}` : "";
}

function buildMatrix(headers, rows) {
  return [headers, ...rows];
}

function addSheet(workbook, name, headers, rows, widths) {
  const sheet = workbook.worksheets.add(name);
  const matrix = buildMatrix(headers, rows);
  sheet.getRangeByIndexes(0, 0, matrix.length, headers.length).values = matrix;
  sheet.getRangeByIndexes(0, 0, 1, headers.length).format = {
    fill: "#1F4E78",
    font: { bold: true, color: "#FFFFFF" },
  };
  sheet.freezePanes.freezeRows(1);
  sheet.showGridLines = false;
  widths.forEach((width, col) => {
    sheet.getRangeByIndexes(0, col, Math.max(matrix.length, 1), 1).format.columnWidthPx = width;
  });
  return sheet;
}

function addSummarySheet(workbook, summaryRows) {
  const sheet = workbook.worksheets.add("Resumo");
  sheet.showGridLines = false;
  sheet.getRange("A1:D1").values = [["Cobertura RCK - CEPs normalizados", "", "", ""]];
  sheet.getRange("A1:D1").format = {
    fill: "#1F4E78",
    font: { bold: true, color: "#FFFFFF" },
  };
  sheet.getRange("A3:B3").values = [["Indicador", "Valor"]];
  sheet.getRange("A3:B3").format = {
    fill: "#D9EAF7",
    font: { bold: true, color: "#1F1F1F" },
  };
  sheet.getRangeByIndexes(3, 0, summaryRows.length, 2).values = summaryRows;
  sheet.getRange("D3:F3").values = [["Regiao", "Faixas unicas", "%"]];
  sheet.getRange("D3:F3").format = {
    fill: "#D9EAF7",
    font: { bold: true, color: "#1F1F1F" },
  };
  sheet.getRange("A:A").format.columnWidthPx = 360;
  sheet.getRange("B:B").format.columnWidthPx = 120;
  sheet.getRange("D:D").format.columnWidthPx = 170;
  sheet.getRange("E:F").format.columnWidthPx = 110;
  return sheet;
}

const lines = rawInput.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
const contextLines = lines.filter((line) => !parseCoverageLine(line, 0));
const rawRows = lines
  .map((line, index) => parseCoverageLine(line, index))
  .filter(Boolean);

const duplicateCounts = new Map();
for (const row of rawRows) {
  const key = `${row.cepStart}|${row.cepEnd}`;
  duplicateCounts.set(key, (duplicateCounts.get(key) ?? 0) + 1);
}

const uniqueByKey = new Map();
for (const row of rawRows) {
  const key = `${row.cepStart}|${row.cepEnd}`;
  if (!uniqueByKey.has(key)) {
    uniqueByKey.set(key, { ...row, occurrences: duplicateCounts.get(key) });
  }
}

const uniqueRows = [...uniqueByKey.values()].sort((a, b) =>
  a.cepStart.localeCompare(b.cepStart) || a.cepEnd.localeCompare(b.cepEnd)
);
const duplicateRows = uniqueRows.filter((row) => row.occurrences > 1);
const invalidRows = rawRows.filter((row) => row.status !== "VALIDO");

const regionCounts = new Map();
for (const row of uniqueRows) {
  regionCounts.set(row.region, (regionCounts.get(row.region) ?? 0) + 1);
}
const totalUnique = uniqueRows.length || 1;

await fs.mkdir(outputDir, { recursive: true });

const workbook = Workbook.create();
const summarySheet = addSummarySheet(workbook, [
  ["Transportadora", "RCK"],
  ["Entradas numericas recebidas", rawRows.length],
  ["Faixas unicas normalizadas", uniqueRows.length],
  ["Duplicidades exatas removidas", rawRows.length - uniqueRows.length],
  ["Faixas com duplicidade", duplicateRows.length],
  ["Entradas invalidas", invalidRows.length],
  ["Linhas de contexto nao contadas como cobertura", contextLines.length],
  ["Regra aplicada a prefixos", "000 no inicio / 999 no fim"],
]);

const regionRows = [...regionCounts.entries()]
  .sort((a, b) => a[0].localeCompare(b[0]))
  .map(([region, count]) => [region, count, count / totalUnique]);
summarySheet.getRangeByIndexes(3, 3, regionRows.length, 3).values = regionRows;
summarySheet.getRangeByIndexes(3, 5, regionRows.length, 1).format.numberFormat = "0.0%";

const normalizedSheet = addSheet(
  workbook,
  "Faixas_Normalizadas",
  [
    "Transportadora",
    "CEP_Inicial",
    "CEP_Final",
    "CEP_Inicial_Formatado",
    "CEP_Final_Formatado",
    "Prefixo_Inicial",
    "Prefixo_Final",
    "Regiao",
    "Ocorrencias_Na_Lista",
    "Observacao",
  ],
  uniqueRows.map((row) => [
    "RCK",
    row.cepStart,
    row.cepEnd,
    formatCep(row.cepStart),
    formatCep(row.cepEnd),
    row.prefixStart,
    row.prefixEnd,
    row.region,
    row.occurrences,
    row.note,
  ]),
  [120, 110, 110, 140, 140, 115, 115, 145, 135, 230],
);
normalizedSheet.getRange(`B2:C${uniqueRows.length + 1}`).format.numberFormat = "00000000";
normalizedSheet.getRange(`F2:G${uniqueRows.length + 1}`).format.numberFormat = "00000";

const receivedSheet = addSheet(
  workbook,
  "Entradas_Recebidas",
  [
    "Ordem",
    "Entrada_Original",
    "CEP_Inicial",
    "CEP_Final",
    "CEP_Inicial_Formatado",
    "CEP_Final_Formatado",
    "Regiao",
    "Duplicado",
  ],
  rawRows.map((row) => [
    row.sourceOrder,
    row.raw,
    row.cepStart,
    row.cepEnd,
    formatCep(row.cepStart),
    formatCep(row.cepEnd),
    row.region,
    duplicateCounts.get(`${row.cepStart}|${row.cepEnd}`) > 1 ? "SIM" : "NAO",
  ]),
  [70, 160, 110, 110, 140, 140, 145, 90],
);
receivedSheet.getRange(`C2:D${rawRows.length + 1}`).format.numberFormat = "00000000";

const duplicateSheet = addSheet(
  workbook,
  "Duplicidades",
  [
    "Entrada_Normalizada",
    "CEP_Inicial",
    "CEP_Final",
    "CEP_Inicial_Formatado",
    "CEP_Final_Formatado",
    "Regiao",
    "Ocorrencias",
  ],
  duplicateRows.map((row) => [
    `${row.prefixStart} a ${row.prefixEnd}`,
    row.cepStart,
    row.cepEnd,
    formatCep(row.cepStart),
    formatCep(row.cepEnd),
    row.region,
    row.occurrences,
  ]),
  [150, 110, 110, 140, 140, 145, 100],
);
duplicateSheet.getRange(`B2:C${duplicateRows.length + 1}`).format.numberFormat = "00000000";

addSheet(
  workbook,
  "Contexto",
  ["Linha", "Conteudo", "Tratamento"],
  contextLines.map((line, index) => [
    index + 1,
    line,
    "Contexto/header; nao contado como faixa operacional",
  ]),
  [70, 520, 300],
);

const inspect = await workbook.inspect({
  kind: "sheet,table",
  include: "name,values",
  range: "Resumo!A1:F12",
  maxChars: 4000,
});
console.log(inspect.ndjson);

const errorScan = await workbook.inspect({
  kind: "match",
  searchTerm: "#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A",
  options: { useRegex: true, maxResults: 50 },
  summary: "final formula error scan",
});
console.log(errorScan.ndjson);

const previewDir = path.join(__dirname, "preview");
await fs.mkdir(previewDir, { recursive: true });
for (const sheetName of [
  "Resumo",
  "Faixas_Normalizadas",
  "Entradas_Recebidas",
  "Duplicidades",
  "Contexto",
]) {
  const preview = await workbook.render({
    sheetName,
    autoCrop: "all",
    scale: 1,
    format: "png",
  });
  await fs.writeFile(
    path.join(previewDir, `${sheetName}.png`),
    new Uint8Array(await preview.arrayBuffer()),
  );
}

const xlsx = await SpreadsheetFile.exportXlsx(workbook);
await xlsx.save(outputPath);

console.log(JSON.stringify({
  outputPath,
  rawRows: rawRows.length,
  uniqueRows: uniqueRows.length,
  duplicateExactRowsRemoved: rawRows.length - uniqueRows.length,
  duplicateRanges: duplicateRows.length,
  invalidRows: invalidRows.length,
}, null, 2));
