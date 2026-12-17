from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter


PROJECT_DIR = Path(__file__).resolve().parents[1]
OUTPUT_DIR = PROJECT_DIR / "outputs"
SOURCE_PATH = OUTPUT_DIR / "Viamex_CEPs.xlsx"
RCK_MODEL_PATH = OUTPUT_DIR / "CEPs_rck.xlsx"
OUTPUT_PATH = OUTPUT_DIR / "CEPs_viamex_faixas_geradas.xlsx"

HEADER_FILL = PatternFill("solid", fgColor="1F4E78")
SUBHEADER_FILL = PatternFill("solid", fgColor="D9EAF7")
WARN_FILL = PatternFill("solid", fgColor="FFF2CC")
ERROR_FILL = PatternFill("solid", fgColor="F4CCCC")
HEADER_FONT = Font(bold=True, color="FFFFFF")
CENTER = Alignment(horizontal="center", vertical="center")


def strip_accents(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", str(value or ""))
    return "".join(ch for ch in normalized if not unicodedata.combining(ch))


def norm_key(value: str) -> str:
    text = strip_accents(value).upper()
    text = re.sub(r"[^A-Z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def clean_text(value) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip())


def normalize_cep(value) -> str:
    digits = re.sub(r"\D", "", str(value or ""))
    if not digits:
        return ""
    if len(digits) < 8:
        digits = digits.zfill(8)
    if len(digits) != 8:
        return ""
    return digits


def normalize_unit(value: str) -> str:
    unit = clean_text(value)
    return "POA" if norm_key(unit) == "ITAQUA" else unit


def join_values(values) -> str:
    return " | ".join(sorted({clean_text(value) for value in values if clean_text(value)}))


def style_header(ws, row=1):
    for cell in ws[row]:
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = CENTER
    ws.freeze_panes = f"A{row + 1}"
    ws.auto_filter.ref = ws.dimensions


def set_widths(ws, widths):
    for idx, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = width


def load_viamex_rows():
    wb = load_workbook(SOURCE_PATH, read_only=True, data_only=True)
    rows = []
    invalid = []
    try:
        ws = wb["CEP_Unid_Cidade_Bairro_Viamex"]
        raw_rows = ws.iter_rows(values_only=True)
        headers = [str(value) if value is not None else "" for value in next(raw_rows)]
        idx = {header: pos for pos, header in enumerate(headers)}
        seen = set()
        duplicate_exact = 0
        for line_number, raw in enumerate(raw_rows, start=2):
            cep = normalize_cep(raw[idx["CEP"]])
            unit_original = clean_text(raw[idx["Unidade"]])
            unit = normalize_unit(unit_original)
            regiao = clean_text(raw[idx["Regiao"]])
            bairro = clean_text(raw[idx["Bairro"]])
            cidade = clean_text(raw[idx["Cidade"]])
            if not cep or not unit or not cidade or not bairro:
                invalid.append(
                    {
                        "Linha_Origem": line_number,
                        "CEP": clean_text(raw[idx["CEP"]]),
                        "Unidade": unit_original,
                        "Cidade": cidade,
                        "Bairro": bairro,
                        "Motivo": "CEP, unidade, cidade ou bairro ausente/invalido",
                    }
                )
                continue
            key = (cep, unit, regiao, bairro, cidade)
            if key in seen:
                duplicate_exact += 1
                continue
            seen.add(key)
            rows.append(
                {
                    "cep": cep,
                    "cep_num": int(cep),
                    "cep5": cep[:5],
                    "unit": unit,
                    "unit_original": unit_original,
                    "regiao": regiao,
                    "bairro": bairro,
                    "cidade": cidade,
                    "cidade_key": norm_key(cidade),
                    "bairro_key": norm_key(bairro),
                    "regiao_key": norm_key(regiao),
                }
            )
        return rows, invalid, duplicate_exact
    finally:
        wb.close()


def detect_conflicts(rows):
    units_by_cep = defaultdict(set)
    units_by_city_bairro = defaultdict(set)
    units_by_city_bairro_cep5 = defaultdict(set)
    for row in rows:
        units_by_cep[row["cep"]].add(row["unit"])
        cb = (row["cidade_key"], row["bairro_key"])
        units_by_city_bairro[cb].add(row["unit"])
        units_by_city_bairro_cep5[(row["cidade_key"], row["bairro_key"], row["cep5"])].add(row["unit"])

    cep_conflicts = {cep: units for cep, units in units_by_cep.items() if len(units) > 1}
    bairro_multi_units = {key: units for key, units in units_by_city_bairro.items() if len(units) > 1}
    cep5_multi_units = {key: units for key, units in units_by_city_bairro_cep5.items() if len(units) > 1}
    return cep_conflicts, bairro_multi_units, cep5_multi_units


def build_segments(rows, cep_conflicts, bairro_multi_units, cep5_multi_units):
    groups = defaultdict(list)
    for row in rows:
        groups[(row["cidade_key"], row["bairro_key"])].append(row)

    segments = []
    for group_key, items in groups.items():
        items.sort(key=lambda item: (item["cep_num"], item["unit"], item["regiao_key"]))
        current = None
        previous_cep = None
        for item in items:
            segment_key = (item["unit"], item["regiao_key"], item["cep5"])
            if current is None or current["segment_key"] != segment_key:
                if current:
                    segments.append(current)
                current = {
                    "segment_key": segment_key,
                    "cidade": item["cidade"],
                    "bairro": item["bairro"],
                    "unit": item["unit"],
                    "units_original": Counter([item["unit_original"]]),
                    "regiao": item["regiao"],
                    "cep_start": item["cep"],
                    "cep_end": item["cep"],
                    "cep_count": 1,
                    "max_gap": 0,
                    "ceps": [item["cep"]],
                    "status_flags": set(),
                }
            else:
                gap = item["cep_num"] - previous_cep if previous_cep is not None else 0
                current["cep_end"] = item["cep"]
                current["cep_count"] += 1
                current["max_gap"] = max(current["max_gap"], gap)
                current["units_original"][item["unit_original"]] += 1
                current["ceps"].append(item["cep"])

            cb = (item["cidade_key"], item["bairro_key"])
            cb5 = (item["cidade_key"], item["bairro_key"], item["cep5"])
            if item["cep"] in cep_conflicts:
                current["status_flags"].add("CEP_MULTI_UNIDADE")
            if cb in bairro_multi_units:
                current["status_flags"].add("BAIRRO_MULTI_UNIDADE")
            if cb5 in cep5_multi_units:
                current["status_flags"].add("CEP5_MULTI_UNIDADE")
            previous_cep = item["cep_num"]

        if current:
            segments.append(current)

    segments.sort(key=lambda item: (item["cidade"], item["bairro"], int(item["cep_start"]), item["unit"], item["regiao"]))
    return segments


def make_output_row(segment):
    status = "OK" if not segment["status_flags"] else " | ".join(sorted(segment["status_flags"]))
    obs = []
    if "BAIRRO_MULTI_UNIDADE" in segment["status_flags"]:
        obs.append("Mesmo bairro/cidade possui mais de uma unidade VIAMEX; nao agrupar por bairro sem unidade.")
    if "CEP5_MULTI_UNIDADE" in segment["status_flags"]:
        obs.append("Mesmo prefixo CEP5 do bairro/cidade possui mais de uma unidade.")
    if "CEP_MULTI_UNIDADE" in segment["status_flags"]:
        obs.append("Mesmo CEP aparece com mais de uma unidade; revisar antes de automatizar.")
    regiao_label = f'{segment["cidade"]} - {segment["bairro"]} - {segment["unit"]}'
    sub_region = f'{segment["cidade"]} / {segment["bairro"]}'
    return [
        regiao_label,
        0.046,
        "",
        "",
        sub_region,
        "",
        "",
        segment["cep_start"],
        segment["cep_end"],
        "VIAMEX",
        segment["unit"],
        join_values(segment["units_original"].keys()),
        segment["cidade"],
        segment["bairro"],
        segment["regiao"],
        segment["cep_start"][:5],
        segment["cep_end"][:5],
        segment["cep_count"],
        segment["max_gap"],
        status,
        " ".join(obs),
    ]


MAIN_HEADERS = [
    "Região",
    "Tarifa em %",
    "Pedágio",
    "Prazo de Entrega",
    "Sub-Região",
    "Frete Minimo",
    "",
    "CEP_min",
    "CEP_max",
    "Transportadora",
    "Unidade",
    "Unidade_Original",
    "Cidade",
    "Bairro",
    "Regiao_VIAMEX",
    "CEP5_min",
    "CEP5_max",
    "CEPs_Base",
    "Maior_Lacuna_Interna",
    "Status",
    "Observacao",
]


def write_main_sheet(wb, segments):
    ws = wb.create_sheet("Tabela_Frete_Viamex")
    ws.append(MAIN_HEADERS)
    for segment in segments:
        ws.append(make_output_row(segment))
    style_header(ws)
    set_widths(ws, [42, 12, 16, 16, 36, 14, 4, 13, 13, 16, 24, 24, 24, 34, 28, 10, 10, 10, 18, 28, 72])
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row, min_col=8, max_col=9):
        for cell in row:
            cell.number_format = "@"
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row):
        status = str(row[MAIN_HEADERS.index("Status")].value or "")
        fill = None
        if "CEP_MULTI_UNIDADE" in status:
            fill = ERROR_FILL
        elif "MULTI_UNIDADE" in status:
            fill = WARN_FILL
        if fill:
            for cell in row:
                cell.fill = fill


def write_conflicts(wb, rows, cep_conflicts, bairro_multi_units, cep5_multi_units):
    sample_by_cb = {}
    for row in rows:
        sample_by_cb.setdefault((row["cidade_key"], row["bairro_key"]), (row["cidade"], row["bairro"]))

    ws = wb.create_sheet("Bairros_Multi_Unidade")
    ws.append(["Cidade", "Bairro", "Unidades", "Qtd_CEPs", "CEP_min", "CEP_max"])
    for key, units in sorted(bairro_multi_units.items()):
        items = [row for row in rows if (row["cidade_key"], row["bairro_key"]) == key]
        cidade, bairro = sample_by_cb[key]
        ws.append([cidade, bairro, join_values(units), len({row["cep"] for row in items}), min(row["cep"] for row in items), max(row["cep"] for row in items)])
    style_header(ws)
    set_widths(ws, [24, 34, 28, 10, 13, 13])

    ws = wb.create_sheet("CEP5_Multi_Unidade")
    ws.append(["Cidade", "Bairro", "CEP5", "Unidades", "Qtd_CEPs", "CEP_min", "CEP_max"])
    for key, units in sorted(cep5_multi_units.items()):
        city_key, bairro_key, cep5 = key
        items = [row for row in rows if (row["cidade_key"], row["bairro_key"], row["cep5"]) == key]
        cidade, bairro = sample_by_cb[(city_key, bairro_key)]
        ws.append([cidade, bairro, cep5, join_values(units), len({row["cep"] for row in items}), min(row["cep"] for row in items), max(row["cep"] for row in items)])
    style_header(ws)
    set_widths(ws, [24, 34, 10, 28, 10, 13, 13])

    ws = wb.create_sheet("CEP_Multi_Unidade")
    ws.append(["CEP", "Unidades", "Cidades_Bairros_Regioes"])
    rows_by_cep = defaultdict(list)
    for row in rows:
        rows_by_cep[row["cep"]].append(row)
    for cep, units in sorted(cep_conflicts.items()):
        details = join_values(f'{row["cidade"]} / {row["bairro"]} / {row["regiao"]}' for row in rows_by_cep[cep])
        ws.append([cep, join_values(units), details])
    style_header(ws)
    set_widths(ws, [13, 28, 90])


def write_invalid(wb, invalid, duplicate_exact):
    ws = wb.create_sheet("Invalidos_Duplicados")
    ws.append(["Tipo", "Linha_Origem", "CEP", "Unidade", "Cidade", "Bairro", "Motivo"])
    for row in invalid:
        ws.append(["INVALIDO", row["Linha_Origem"], row["CEP"], row["Unidade"], row["Cidade"], row["Bairro"], row["Motivo"]])
    if duplicate_exact:
        ws.append(["DUPLICADOS_EXATOS_REMOVIDOS", "", "", "", "", "", duplicate_exact])
    style_header(ws)
    set_widths(ws, [26, 12, 13, 24, 24, 34, 60])


def write_summary(wb, rows, segments, invalid, duplicate_exact, cep_conflicts, bairro_multi_units, cep5_multi_units):
    ws = wb.create_sheet("Resumo")
    ws.append(["Tabela frete VIAMEX por faixas de CEP"])
    ws["A1"].fill = HEADER_FILL
    ws["A1"].font = HEADER_FONT
    ws.append([])
    ws.append(["Indicador", "Valor"])
    for cell in ws[3]:
        cell.fill = SUBHEADER_FILL
        cell.font = Font(bold=True)
    summary_rows = [
        ["Arquivo origem", str(SOURCE_PATH)],
        ["Arquivo modelo RCK", str(RCK_MODEL_PATH)],
        ["Linhas validas VIAMEX", len(rows)],
        ["Faixas geradas", len(segments)],
        ["Linhas invalidas", len(invalid)],
        ["Duplicados exatos removidos", duplicate_exact],
        ["CEPs com multiplas unidades", len(cep_conflicts)],
        ["Bairros/cidades com multiplas unidades", len(bairro_multi_units)],
        ["Bairro/cidade/CEP5 com multiplas unidades", len(cep5_multi_units)],
        ["Regra unidade", "ITAQUA normalizado para POA"],
        ["Regra tarifa", "0,046 preenchido como tarifa padrao VIAMEX; revisar se houver variacao por contrato/regiao."],
    ]
    for row in summary_rows:
        ws.append(row)
    ws.append([])
    ws.append(["Unidade", "Faixas", "CEPs base"])
    for cell in ws[ws.max_row]:
        cell.fill = SUBHEADER_FILL
        cell.font = Font(bold=True)
    by_unit_segments = Counter(segment["unit"] for segment in segments)
    by_unit_ceps = Counter(row["unit"] for row in rows)
    for unit in sorted(by_unit_segments):
        ws.append([unit, by_unit_segments[unit], by_unit_ceps[unit]])
    set_widths(ws, [42, 18, 18])


def write_dictionary(wb):
    ws = wb.create_sheet("Dicionario")
    rows = [
        ["Campo", "Uso"],
        ["Região", "Descricao legivel da faixa: cidade, bairro e unidade."],
        ["Tarifa em %", "Preenchida como 0,046 com base na tarifa padrao VIAMEX informada; revisar contrato."],
        ["CEP_min / CEP_max", "Faixa em 8 digitos para preservar excecoes finas como 01017000."],
        ["Unidade", "Unidade normalizada; ITAQUA foi convertido para POA."],
        ["Regiao_VIAMEX", "Regiao operacional informada pela transportadora."],
        ["CEPs_Base", "Quantidade de CEPs da base original dentro da faixa compactada."],
        ["Maior_Lacuna_Interna", "Maior salto numerico entre CEPs da base dentro da faixa; use para revisar faixas amplas."],
        ["Status", "OK, BAIRRO_MULTI_UNIDADE, CEP5_MULTI_UNIDADE ou CEP_MULTI_UNIDADE."],
    ]
    for row in rows:
        ws.append(row)
    style_header(ws)
    set_widths(ws, [28, 90])


def verify_workbook():
    wb = load_workbook(OUTPUT_PATH, read_only=True, data_only=True)
    try:
        return {ws.title: {"rows": ws.max_row, "columns": ws.max_column} for ws in wb.worksheets}
    finally:
        wb.close()


def main():
    rows, invalid, duplicate_exact = load_viamex_rows()
    cep_conflicts, bairro_multi_units, cep5_multi_units = detect_conflicts(rows)
    segments = build_segments(rows, cep_conflicts, bairro_multi_units, cep5_multi_units)

    wb = Workbook()
    wb.remove(wb.active)
    write_summary(wb, rows, segments, invalid, duplicate_exact, cep_conflicts, bairro_multi_units, cep5_multi_units)
    write_main_sheet(wb, segments)
    write_conflicts(wb, rows, cep_conflicts, bairro_multi_units, cep5_multi_units)
    write_invalid(wb, invalid, duplicate_exact)
    write_dictionary(wb)
    wb.save(OUTPUT_PATH)
    print({"output": str(OUTPUT_PATH), "sheets": verify_workbook(), "faixas": len(segments), "valid_rows": len(rows)})


if __name__ == "__main__":
    main()
