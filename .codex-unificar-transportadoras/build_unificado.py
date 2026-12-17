from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter


PROJECT_DIR = Path(__file__).resolve().parents[1]
OUTPUT_DIR = PROJECT_DIR / "outputs"
RCK_PATH = OUTPUT_DIR / "rck_ceps_normalizados.xlsx"
VIAMEX_PATH = OUTPUT_DIR / "viamex_ceps_normalizados.xlsx"
OUTPUT_PATH = OUTPUT_DIR / "mapa_unificado_rck_viamex.xlsx"

HEADER_FILL = PatternFill("solid", fgColor="1F4E78")
SUBHEADER_FILL = PatternFill("solid", fgColor="D9EAF7")
HEADER_FONT = Font(bold=True, color="FFFFFF")
SUBHEADER_FONT = Font(bold=True, color="1F1F1F")
CENTER = Alignment(horizontal="center")


def normalize_cep(value) -> str:
    if value is None:
        return ""
    digits = "".join(ch for ch in str(value).strip() if ch.isdigit())
    if not digits or len(digits) > 8:
        return ""
    return digits.zfill(8)


def format_cep(cep: str) -> str:
    return f"{cep[:5]}-{cep[5:]}" if len(cep) == 8 else ""


def write_cell(ws, value, fill=None, font=None, alignment=None):
    c = WriteOnlyCell(ws, value=value)
    if fill:
        c.fill = fill
    if font:
        c.font = font
    if alignment:
        c.alignment = alignment
    return c


def header_row(ws, values):
    return [write_cell(ws, value, HEADER_FILL, HEADER_FONT, CENTER) for value in values]


def subheader_row(ws, values):
    return [write_cell(ws, value, SUBHEADER_FILL, SUBHEADER_FONT, CENTER) for value in values]


def set_widths(ws, widths):
    for idx, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = width


def apply_table_view(ws, row_count, col_count):
    ws.freeze_panes = "A2"
    if row_count > 1 and col_count > 1:
        ws.auto_filter.ref = f"A1:{get_column_letter(col_count)}{row_count}"


def join_values(values, limit=12):
    clean = sorted({str(value).strip() for value in values if value and str(value).strip()})
    if not clean:
        return ""
    if len(clean) <= limit:
        return " | ".join(clean)
    return " | ".join(clean[:limit]) + f" | +{len(clean) - limit}"


def load_rck_ranges():
    wb = load_workbook(RCK_PATH, read_only=True, data_only=True)
    try:
        ws = wb["Faixas_Normalizadas"]
        rows = ws.iter_rows(values_only=True)
        headers = [str(value) if value is not None else "" for value in next(rows)]
        index = {header: pos for pos, header in enumerate(headers)}
        ranges = []
        for row in rows:
            cep_start = normalize_cep(row[index["CEP_Inicial"]])
            cep_end = normalize_cep(row[index["CEP_Final"]])
            if not cep_start or not cep_end:
                continue
            ranges.append(
                {
                    "transportadora": "RCK",
                    "cep_start": cep_start,
                    "cep_end": cep_end,
                    "prefix_start": cep_start[:5],
                    "prefix_end": cep_end[:5],
                    "region": row[index["Regiao"]] or "",
                    "occurrences": row[index["Ocorrencias_Na_Lista"]] or 1,
                }
            )
        return sorted(ranges, key=lambda item: (item["cep_start"], item["cep_end"]))
    finally:
        wb.close()


def add_viamex_entry(entries, cep, source, unit, region, city):
    if not cep:
        return
    entry = entries.setdefault(
        cep,
        {
            "sources": set(),
            "units": set(),
            "regions": set(),
            "cities": set(),
        },
    )
    entry["sources"].add(source)
    if unit:
        entry["units"].add(str(unit).strip())
    if region:
        entry["regions"].add(str(region).strip())
    if city:
        entry["cities"].add(str(city).strip())


def load_viamex_entries():
    wb = load_workbook(VIAMEX_PATH, read_only=True, data_only=True)
    entries = {}
    try:
        ws = wb["Viamex_Normalizado"]
        rows = ws.iter_rows(values_only=True)
        headers = [str(value) if value is not None else "" for value in next(rows)]
        idx = {header: pos for pos, header in enumerate(headers)}
        for row in rows:
            cep = normalize_cep(row[idx["CEP_Normalizado"]])
            add_viamex_entry(
                entries,
                cep,
                "Viamex",
                row[idx["Filial"]],
                row[idx["Regiao"]],
                row[idx["Cidade"]],
            )

        ws = wb["Viamex_Unidade_Normalizado"]
        rows = ws.iter_rows(values_only=True)
        headers = [str(value) if value is not None else "" for value in next(rows)]
        idx = {header: pos for pos, header in enumerate(headers)}
        for row in rows:
            cep = normalize_cep(row[idx["CEP_Normalizado"]])
            unit = row[idx["Unidade_Final"]] or row[idx["Unidade_Origem"]]
            add_viamex_entry(
                entries,
                cep,
                "Viamex Unidade",
                unit,
                row[idx["Regiao"]],
                row[idx["Cidade"]],
            )
        return entries
    finally:
        wb.close()


def matching_rck_ranges(cep, rck_ranges):
    cep_number = int(cep)
    matches = []
    for item in rck_ranges:
        if int(item["cep_start"]) <= cep_number <= int(item["cep_end"]):
            matches.append(item)
    return matches


def build_prefix_maps(viamex_entries, rck_ranges):
    viamex_prefixes = defaultdict(lambda: {"count": 0, "units": set(), "cities": set()})
    for cep, entry in viamex_entries.items():
        prefix = cep[:5]
        viamex_prefixes[prefix]["count"] += 1
        viamex_prefixes[prefix]["units"].update(entry["units"])
        viamex_prefixes[prefix]["cities"].update(entry["cities"])

    rck_prefixes = defaultdict(list)
    for item in rck_ranges:
        start = int(item["prefix_start"])
        end = int(item["prefix_end"])
        for prefix_number in range(start, end + 1):
            prefix = str(prefix_number).zfill(5)
            rck_prefixes[prefix].append(item)

    return viamex_prefixes, rck_prefixes


def prefix_status(prefix, viamex_prefixes, rck_prefixes):
    has_viamex = prefix in viamex_prefixes
    has_rck = prefix in rck_prefixes
    if has_viamex and has_rck:
        return "VIAMEX_E_RCK"
    if has_viamex:
        return "SOMENTE_VIAMEX"
    if has_rck:
        return "SOMENTE_RCK"
    return "SEM_COBERTURA"


def write_resumo(wb, stats, unit_summary, prefix_summary):
    ws = wb.create_sheet("Resumo")
    set_widths(ws, [34, 18, 4, 26, 16, 16])
    ws.append([write_cell(ws, "Mapa unificado RCK + VIAMEX", HEADER_FILL, HEADER_FONT)])
    ws.append([])
    ws.append(subheader_row(ws, ["Indicador", "Valor"]))
    for label, value in stats:
        ws.append([label, value])
    ws.append([])
    ws.append(subheader_row(ws, ["Unidade VIAMEX", "CEPs unicos", "Sobrepoe RCK", "Somente VIAMEX"]))
    for unit, values in unit_summary:
        ws.append([unit, values["total"], values["rck_overlap"], values["only_viamex"]])
    ws.append([])
    ws.append(subheader_row(ws, ["Status Prefixo", "Prefixos"]))
    for status, count in prefix_summary:
        ws.append([status, count])


def write_mapa_cep(wb, viamex_entries, rck_ranges):
    headers = [
        "CEP_Normalizado",
        "CEP_Formatado",
        "Prefixo",
        "VIAMEX_Atende",
        "VIAMEX_Unidades",
        "VIAMEX_Regioes",
        "VIAMEX_Cidades",
        "VIAMEX_Fontes",
        "Conflito_Unidade_VIAMEX",
        "RCK_Atende",
        "RCK_Faixas",
        "RCK_Regioes",
        "Transportadoras_Cobrem",
        "Status_Cobertura",
        "Transportadora_Decidida",
        "Unidade_Decidida",
        "Observacao_Decisao",
    ]
    ws = wb.create_sheet("Mapa_CEP_Unificado")
    set_widths(ws, [16, 16, 10, 14, 34, 42, 34, 22, 22, 12, 42, 22, 26, 24, 24, 22, 30])
    ws.append(header_row(ws, headers))

    row_count = 1
    for cep in sorted(viamex_entries):
        entry = viamex_entries[cep]
        rck_matches = matching_rck_ranges(cep, rck_ranges)
        has_rck = bool(rck_matches)
        units = join_values(entry["units"], limit=20)
        rck_ranges_text = join_values(
            [f'{format_cep(item["cep_start"])} a {format_cep(item["cep_end"])}' for item in rck_matches],
            limit=5,
        )
        rck_regions = join_values([item["region"] for item in rck_matches], limit=5)
        transportadoras = "VIAMEX | RCK" if has_rck else "VIAMEX"
        status = "SOBREPOSICAO_VIAMEX_RCK" if has_rck else "SOMENTE_VIAMEX"
        ws.append(
            [
                cep,
                format_cep(cep),
                cep[:5],
                "SIM",
                units,
                join_values(entry["regions"], limit=20),
                join_values(entry["cities"], limit=12),
                join_values(entry["sources"], limit=4),
                "SIM" if len(entry["units"]) > 1 else "NAO",
                "SIM" if has_rck else "NAO",
                rck_ranges_text,
                rck_regions,
                transportadoras,
                status,
                "",
                "",
                "",
            ]
        )
        row_count += 1

    apply_table_view(ws, row_count, len(headers))


def write_rck_faixas(wb, rck_ranges, viamex_entries, viamex_prefixes):
    headers = [
        "Transportadora",
        "CEP_Inicial",
        "CEP_Final",
        "CEP_Inicial_Formatado",
        "CEP_Final_Formatado",
        "Prefixo_Inicial",
        "Prefixo_Final",
        "Regiao_RCK",
        "Unidade",
        "Prefixos_Cobertos",
        "CEPs_VIAMEX_Na_Faixa",
        "Unidades_VIAMEX_Na_Faixa",
        "Status_Faixa_Versus_VIAMEX",
    ]
    ws = wb.create_sheet("RCK_Faixas")
    set_widths(ws, [18, 16, 16, 18, 18, 14, 14, 20, 14, 16, 20, 42, 30])
    ws.append(header_row(ws, headers))
    row_count = 1
    for item in rck_ranges:
        prefix_start = int(item["prefix_start"])
        prefix_end = int(item["prefix_end"])
        prefixes = [str(value).zfill(5) for value in range(prefix_start, prefix_end + 1)]
        viamex_prefix_overlap = [prefix for prefix in prefixes if prefix in viamex_prefixes]
        viamex_count = 0
        units = set()
        start = int(item["cep_start"])
        end = int(item["cep_end"])
        for cep, entry in viamex_entries.items():
            cep_number = int(cep)
            if start <= cep_number <= end:
                viamex_count += 1
                units.update(entry["units"])

        if not viamex_prefix_overlap:
            status = "SOMENTE_RCK_NA_FAIXA"
        elif len(viamex_prefix_overlap) == len(prefixes):
            status = "SOBREPOSICAO_TOTAL_POR_PREFIXO"
        else:
            status = "SOBREPOSICAO_PARCIAL_POR_PREFIXO"

        ws.append(
            [
                "RCK",
                item["cep_start"],
                item["cep_end"],
                format_cep(item["cep_start"]),
                format_cep(item["cep_end"]),
                item["prefix_start"],
                item["prefix_end"],
                item["region"],
                "SEM_UNIDADE",
                len(prefixes),
                viamex_count,
                join_values(units, limit=20),
                status,
            ]
        )
        row_count += 1
    apply_table_view(ws, row_count, len(headers))


def write_prefixos(wb, viamex_prefixes, rck_prefixes):
    headers = [
        "Prefixo",
        "VIAMEX_CEPs_Unicos",
        "VIAMEX_Unidades",
        "VIAMEX_Cidades",
        "RCK_Atende_Prefixo",
        "RCK_Faixas",
        "Status_Prefixo",
        "Transportadora_Decidida",
        "Unidade_Decidida",
        "Observacao_Decisao",
    ]
    ws = wb.create_sheet("Comparativo_Prefixos")
    set_widths(ws, [12, 18, 38, 38, 18, 42, 22, 24, 22, 30])
    ws.append(header_row(ws, headers))
    row_count = 1
    for prefix in sorted(set(viamex_prefixes) | set(rck_prefixes)):
        rck_matches = rck_prefixes.get(prefix, [])
        rck_ranges_text = join_values(
            [f'{format_cep(item["cep_start"])} a {format_cep(item["cep_end"])}' for item in rck_matches],
            limit=5,
        )
        viamex_item = viamex_prefixes.get(prefix, {"count": 0, "units": set(), "cities": set()})
        ws.append(
            [
                prefix,
                viamex_item["count"],
                join_values(viamex_item["units"], limit=20),
                join_values(viamex_item["cities"], limit=12),
                "SIM" if rck_matches else "NAO",
                rck_ranges_text,
                prefix_status(prefix, viamex_prefixes, rck_prefixes),
                "",
                "",
                "",
            ]
        )
        row_count += 1
    apply_table_view(ws, row_count, len(headers))


def write_decisao(wb, viamex_prefixes, rck_prefixes):
    headers = [
        "Prefixo",
        "Status_Prefixo",
        "VIAMEX_CEPs_Unicos",
        "VIAMEX_Unidades",
        "RCK_Atende",
        "Transportadora_Decidida",
        "Unidade_Decidida",
        "Motivo_Decisao",
        "Observacao",
    ]
    ws = wb.create_sheet("Decisao_Regioes")
    set_widths(ws, [12, 22, 18, 38, 14, 24, 22, 30, 32])
    ws.append(header_row(ws, headers))
    row_count = 1
    for prefix in sorted(set(viamex_prefixes) | set(rck_prefixes)):
        viamex_item = viamex_prefixes.get(prefix, {"count": 0, "units": set()})
        ws.append(
            [
                prefix,
                prefix_status(prefix, viamex_prefixes, rck_prefixes),
                viamex_item["count"],
                join_values(viamex_item["units"], limit=20),
                "SIM" if prefix in rck_prefixes else "NAO",
                "",
                "",
                "",
                "",
            ]
        )
        row_count += 1
    apply_table_view(ws, row_count, len(headers))


def build_unit_summary(viamex_entries, rck_ranges):
    summary = defaultdict(lambda: {"total": 0, "rck_overlap": 0, "only_viamex": 0})
    for cep, entry in viamex_entries.items():
        has_rck = bool(matching_rck_ranges(cep, rck_ranges))
        units = entry["units"] or {"(sem unidade)"}
        for unit in units:
            summary[unit]["total"] += 1
            if has_rck:
                summary[unit]["rck_overlap"] += 1
            else:
                summary[unit]["only_viamex"] += 1

    return sorted(summary.items(), key=lambda item: (-item[1]["total"], item[0]))


def write_unidades(wb, unit_summary):
    headers = ["Unidade_VIAMEX", "CEPs_Unicos", "Sobrepoe_RCK", "Somente_VIAMEX"]
    ws = wb.create_sheet("Resumo_Unidades")
    set_widths(ws, [34, 14, 14, 16])
    ws.append(header_row(ws, headers))
    row_count = 1
    for unit, values in unit_summary:
        ws.append([unit, values["total"], values["rck_overlap"], values["only_viamex"]])
        row_count += 1
    apply_table_view(ws, row_count, len(headers))


def write_rck_prefixos(wb, rck_prefixes):
    headers = ["Prefixo", "RCK_Faixas", "Regiao_RCK"]
    ws = wb.create_sheet("RCK_Prefixos")
    set_widths(ws, [12, 42, 20])
    ws.append(header_row(ws, headers))
    row_count = 1
    for prefix, items in sorted(rck_prefixes.items()):
        ws.append(
            [
                prefix,
                join_values([f'{format_cep(item["cep_start"])} a {format_cep(item["cep_end"])}' for item in items], limit=5),
                join_values([item["region"] for item in items], limit=5),
            ]
        )
        row_count += 1
    apply_table_view(ws, row_count, len(headers))


def build_stats(viamex_entries, rck_ranges, viamex_prefixes, rck_prefixes):
    viamex_rck_overlap = 0
    conflict_units = 0
    for cep, entry in viamex_entries.items():
        if matching_rck_ranges(cep, rck_ranges):
            viamex_rck_overlap += 1
        if len(entry["units"]) > 1:
            conflict_units += 1

    prefix_counts = Counter(
        prefix_status(prefix, viamex_prefixes, rck_prefixes)
        for prefix in set(viamex_prefixes) | set(rck_prefixes)
    )

    stats = [
        ["CEPs unicos VIAMEX", len(viamex_entries)],
        ["Faixas unicas RCK", len(rck_ranges)],
        ["CEPs VIAMEX tambem cobertos pela RCK", viamex_rck_overlap],
        ["CEPs somente VIAMEX", len(viamex_entries) - viamex_rck_overlap],
        ["CEPs VIAMEX com mais de uma unidade", conflict_units],
        ["Prefixos VIAMEX", len(viamex_prefixes)],
        ["Prefixos RCK", len(rck_prefixes)],
        ["Prefixos no mapa de decisao", len(set(viamex_prefixes) | set(rck_prefixes))],
    ]
    return stats, sorted(prefix_counts.items())


def verify_output(path):
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        result = {}
        for ws in wb.worksheets:
            rows = 0
            sample = []
            for row in ws.iter_rows(values_only=True):
                rows += 1
                if len(sample) < 4:
                    sample.append([str(value) if value is not None else "" for value in row[:8]])
            result[ws.title] = {"rows": rows, "sample": sample}
        return result
    finally:
        wb.close()


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    rck_ranges = load_rck_ranges()
    viamex_entries = load_viamex_entries()
    viamex_prefixes, rck_prefixes = build_prefix_maps(viamex_entries, rck_ranges)
    stats, prefix_summary = build_stats(viamex_entries, rck_ranges, viamex_prefixes, rck_prefixes)
    unit_summary = build_unit_summary(viamex_entries, rck_ranges)

    wb = Workbook(write_only=True)
    write_resumo(wb, stats, unit_summary, prefix_summary)
    write_decisao(wb, viamex_prefixes, rck_prefixes)
    write_prefixos(wb, viamex_prefixes, rck_prefixes)
    write_mapa_cep(wb, viamex_entries, rck_ranges)
    write_rck_faixas(wb, rck_ranges, viamex_entries, viamex_prefixes)
    write_rck_prefixos(wb, rck_prefixes)
    write_unidades(wb, unit_summary)

    wb.save(OUTPUT_PATH)
    verification = verify_output(OUTPUT_PATH)
    print(
        {
            "output": str(OUTPUT_PATH),
            "stats": {label: value for label, value in stats},
            "prefix_summary": dict(prefix_summary),
            "sheets": {name: item["rows"] for name, item in verification.items()},
            "samples": {
                "Resumo_Unidades": verification["Resumo_Unidades"]["sample"],
                "Mapa_CEP_Unificado": verification["Mapa_CEP_Unificado"]["sample"],
                "Comparativo_Prefixos": verification["Comparativo_Prefixos"]["sample"],
            },
        }
    )


if __name__ == "__main__":
    main()
