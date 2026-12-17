from __future__ import annotations

import re
from collections import Counter, defaultdict
from pathlib import Path

import openpyxl
from openpyxl import Workbook, load_workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Alignment, Font, PatternFill


PROJECT_DIR = Path(__file__).resolve().parents[1]
SOURCE_PATH = Path(r"C:\Users\Rodolfo\Downloads\Mapa de Atendimento Castanhão.xlsx")
OUTPUT_DIR = PROJECT_DIR / "outputs"
OUTPUT_PATH = OUTPUT_DIR / "viamex_ceps_normalizados.xlsx"

SOURCE_SHEETS = ["Viamex", "Viamex Unidade"]

HEADER_FILL = PatternFill("solid", fgColor="1F4E78")
SUBHEADER_FILL = PatternFill("solid", fgColor="D9EAF7")
HEADER_FONT = Font(bold=True, color="FFFFFF")
SUBHEADER_FONT = Font(bold=True, color="1F1F1F")
NORMAL_FONT = Font(color="1F1F1F")


def normalize_cep(value):
    if value is None:
        return "", "VAZIO"

    text = str(value).strip()
    if text.endswith(".0"):
        text = text[:-2]

    digits = re.sub(r"\D", "", text)
    if not digits:
        return "", "SEM_DIGITOS"
    if len(digits) > 8:
        return digits, "INVALIDO_MAIS_DE_8_DIGITOS"
    if len(digits) < 8:
        return digits.zfill(8), f"PREENCHIDO_{len(digits)}_PARA_8"
    return digits, "OK"


def format_cep(cep):
    if not cep or len(cep) != 8:
        return ""
    return f"{cep[:5]}-{cep[5:]}"


def cell(ws, value, fill=None, font=None, align=None):
    c = WriteOnlyCell(ws, value=value)
    if fill:
        c.fill = fill
    if font:
        c.font = font
    if align:
        c.alignment = align
    return c


def header_row(ws, values):
    return [cell(ws, value, HEADER_FILL, HEADER_FONT, Alignment(horizontal="center")) for value in values]


def subheader_row(ws, values):
    return [cell(ws, value, SUBHEADER_FILL, SUBHEADER_FONT, Alignment(horizontal="center")) for value in values]


def set_widths(ws, widths):
    for idx, width in enumerate(widths, start=1):
        letter = openpyxl.utils.get_column_letter(idx)
        ws.column_dimensions[letter].width = width


def apply_filter(ws, total_rows, total_cols):
    if total_rows >= 1 and total_cols >= 1:
        last_col = openpyxl.utils.get_column_letter(total_cols)
        ws.auto_filter.ref = f"A1:{last_col}{total_rows}"
        ws.freeze_panes = "A2"


def read_sheet_rows(workbook_path, sheet_name):
    wb = load_workbook(workbook_path, read_only=True, data_only=True)
    try:
        ws = wb[sheet_name]
        for row_number, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
            yield row_number, row
    finally:
        wb.close()


def collect_stats():
    stats = {}
    cep_counts = {}
    exceptions = []
    unidade_counts = defaultdict(Counter)
    prefix_counts = defaultdict(Counter)

    for sheet_name in SOURCE_SHEETS:
        counter = Counter()
        status_counter = Counter()
        total_rows = 0

        for row_number, row in read_sheet_rows(SOURCE_PATH, sheet_name):
            total_rows += 1
            cep, status = normalize_cep(row[0] if row else None)
            status_counter[status] += 1

            if cep and len(cep) == 8:
                counter[cep] += 1
                prefix_counts[sheet_name][cep[:5]] += 1

            if status in {"VAZIO", "SEM_DIGITOS", "INVALIDO_MAIS_DE_8_DIGITOS"}:
                exceptions.append([sheet_name, row_number, row[0] if row else "", status])

            if sheet_name == "Viamex":
                unidade = row[4] if len(row) > 4 and row[4] else "(sem filial)"
            else:
                unidade = row[4] if len(row) > 4 and row[4] else row[1] if len(row) > 1 and row[1] else "(sem unidade)"
            unidade_counts[sheet_name][str(unidade)] += 1

        duplicate_ceps = sum(1 for count in counter.values() if count > 1)
        duplicate_extra_rows = sum(count - 1 for count in counter.values() if count > 1)
        padded_rows = sum(count for status, count in status_counter.items() if status.startswith("PREENCHIDO_"))
        valid_rows = sum(count for status, count in status_counter.items() if status == "OK" or status.startswith("PREENCHIDO_"))

        stats[sheet_name] = {
            "total_rows": total_rows,
            "valid_rows": valid_rows,
            "unique_ceps": len(counter),
            "duplicate_ceps": duplicate_ceps,
            "duplicate_extra_rows": duplicate_extra_rows,
            "padded_rows": padded_rows,
            "empty_or_invalid": total_rows - valid_rows,
            "status_counter": status_counter,
        }
        cep_counts[sheet_name] = counter

    viamex_set = set(cep_counts["Viamex"])
    unidade_set = set(cep_counts["Viamex Unidade"])
    comparison = {
        "consolidated_unique": len(viamex_set | unidade_set),
        "intersection": len(viamex_set & unidade_set),
        "only_viamex": viamex_set - unidade_set,
        "only_unidade": unidade_set - viamex_set,
    }

    return stats, cep_counts, exceptions, unidade_counts, prefix_counts, comparison


def write_resumo(wb, stats, unidade_counts, comparison):
    ws = wb.create_sheet("Resumo")
    set_widths(ws, [28, 14, 14, 14, 14, 16, 18, 18])
    ws.append([cell(ws, "VIAMEX - CEPs normalizados", HEADER_FILL, HEADER_FONT)])
    ws.append([])
    ws.append(subheader_row(ws, [
        "Origem",
        "Linhas",
        "CEPs validos",
        "CEPs unicos",
        "CEPs duplicados",
        "Linhas duplicadas",
        "Zeros preenchidos",
        "Vazios/invalidos",
    ]))
    for sheet_name in SOURCE_SHEETS:
        item = stats[sheet_name]
        ws.append([
            sheet_name,
            item["total_rows"],
            item["valid_rows"],
            item["unique_ceps"],
            item["duplicate_ceps"],
            item["duplicate_extra_rows"],
            item["padded_rows"],
            item["empty_or_invalid"],
        ])

    ws.append([])
    ws.append(subheader_row(ws, ["Comparativo entre abas", "Quantidade"]))
    ws.append(["CEPs unicos consolidados", comparison["consolidated_unique"]])
    ws.append(["CEPs presentes nas duas abas", comparison["intersection"]])
    ws.append(["Somente na aba Viamex", len(comparison["only_viamex"])])
    ws.append(["Somente na aba Viamex Unidade", len(comparison["only_unidade"])])

    ws.append([])
    ws.append(subheader_row(ws, ["Origem", "Filial/Unidade", "Linhas"]))
    for sheet_name in SOURCE_SHEETS:
        for unidade, count in unidade_counts[sheet_name].most_common():
            ws.append([sheet_name, unidade, count])


def write_viamex_sheet(wb, cep_counts):
    headers = [
        "Linha_Origem",
        "CEP_Original",
        "CEP_Normalizado",
        "CEP_Formatado",
        "Prefixo",
        "Status_Normalizacao",
        "Duplicado_Na_Aba",
        "Regiao",
        "Cidade",
        "Cidade_Sem_Pontuacao",
        "Filial",
    ]
    ws = wb.create_sheet("Viamex_Normalizado")
    set_widths(ws, [12, 14, 14, 14, 10, 24, 16, 24, 26, 28, 18])
    ws.append(header_row(ws, headers))
    row_count = 1
    for row_number, row in read_sheet_rows(SOURCE_PATH, "Viamex"):
        cep, status = normalize_cep(row[0] if row else None)
        ws.append([
            row_number,
            "" if row[0] is None else str(row[0]),
            cep,
            format_cep(cep),
            cep[:5] if len(cep) == 8 else "",
            status,
            "SIM" if cep and cep_counts["Viamex"][cep] > 1 else "NAO",
            row[1] if len(row) > 1 and row[1] is not None else "",
            row[2] if len(row) > 2 and row[2] is not None else "",
            row[3] if len(row) > 3 and row[3] is not None else "",
            row[4] if len(row) > 4 and row[4] is not None else "",
        ])
        row_count += 1
    apply_filter(ws, row_count, len(headers))


def write_unidade_sheet(wb, cep_counts):
    headers = [
        "Linha_Origem",
        "CEP_Original",
        "CEP_Normalizado",
        "CEP_Formatado",
        "Prefixo",
        "Status_Normalizacao",
        "Duplicado_Na_Aba",
        "Unidade_Origem",
        "Regiao",
        "Cidade",
        "Unidade_Final",
        "Regioes_JMK",
    ]
    ws = wb.create_sheet("Viamex_Unidade_Normalizado")
    set_widths(ws, [12, 14, 14, 14, 10, 24, 16, 24, 28, 26, 24, 18])
    ws.append(header_row(ws, headers))
    row_count = 1
    for row_number, row in read_sheet_rows(SOURCE_PATH, "Viamex Unidade"):
        cep, status = normalize_cep(row[0] if row else None)
        ws.append([
            row_number,
            "" if row[0] is None else str(row[0]),
            cep,
            format_cep(cep),
            cep[:5] if len(cep) == 8 else "",
            status,
            "SIM" if cep and cep_counts["Viamex Unidade"][cep] > 1 else "NAO",
            row[1] if len(row) > 1 and row[1] is not None else "",
            row[2] if len(row) > 2 and row[2] is not None else "",
            row[3] if len(row) > 3 and row[3] is not None else "",
            row[4] if len(row) > 4 and row[4] is not None else "",
            row[5] if len(row) > 5 and row[5] is not None else "",
        ])
        row_count += 1
    apply_filter(ws, row_count, len(headers))


def write_duplicidades(wb, cep_counts):
    headers = ["Origem", "CEP_Normalizado", "CEP_Formatado", "Ocorrencias"]
    ws = wb.create_sheet("Duplicidades")
    set_widths(ws, [24, 16, 16, 14])
    ws.append(header_row(ws, headers))
    row_count = 1
    for sheet_name in SOURCE_SHEETS:
        for cep, count in sorted(cep_counts[sheet_name].items()):
            if count > 1:
                ws.append([sheet_name, cep, format_cep(cep), count])
                row_count += 1
    apply_filter(ws, row_count, len(headers))


def write_excecoes(wb, exceptions):
    headers = ["Origem", "Linha_Origem", "CEP_Original", "Status"]
    ws = wb.create_sheet("Excecoes")
    set_widths(ws, [24, 14, 16, 26])
    ws.append(header_row(ws, headers))
    for item in exceptions:
        ws.append(item)
    apply_filter(ws, len(exceptions) + 1, len(headers))


def write_comparativo(wb, comparison):
    headers = ["Status_Comparativo", "CEP_Normalizado", "CEP_Formatado"]
    ws = wb.create_sheet("Comparativo_Abas")
    set_widths(ws, [30, 16, 16])
    ws.append(header_row(ws, headers))
    row_count = 1
    for cep in sorted(comparison["only_viamex"]):
        ws.append(["SOMENTE_VIAMEX", cep, format_cep(cep)])
        row_count += 1
    for cep in sorted(comparison["only_unidade"]):
        ws.append(["SOMENTE_VIAMEX_UNIDADE", cep, format_cep(cep)])
        row_count += 1
    apply_filter(ws, row_count, len(headers))


def write_prefix_summary(wb, prefix_counts):
    headers = ["Origem", "Prefixo", "CEPs"]
    ws = wb.create_sheet("Resumo_Prefixos")
    set_widths(ws, [24, 12, 12])
    ws.append(header_row(ws, headers))
    row_count = 1
    for sheet_name in SOURCE_SHEETS:
        for prefix, count in sorted(prefix_counts[sheet_name].items()):
            ws.append([sheet_name, prefix, count])
            row_count += 1
    apply_filter(ws, row_count, len(headers))


def verify_output(path):
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        return {
            "sheets": wb.sheetnames,
            "rows": {ws.title: ws.max_row for ws in wb.worksheets},
        }
    finally:
        wb.close()


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    stats, cep_counts, exceptions, unidade_counts, prefix_counts, comparison = collect_stats()

    wb = Workbook(write_only=True)
    write_resumo(wb, stats, unidade_counts, comparison)
    write_viamex_sheet(wb, cep_counts)
    write_unidade_sheet(wb, cep_counts)
    write_duplicidades(wb, cep_counts)
    write_excecoes(wb, exceptions)
    write_comparativo(wb, comparison)
    write_prefix_summary(wb, prefix_counts)

    wb.save(OUTPUT_PATH)
    verification = verify_output(OUTPUT_PATH)

    print({
        "output": str(OUTPUT_PATH),
        "stats": {
            sheet_name: {
                "total_rows": stats[sheet_name]["total_rows"],
                "valid_rows": stats[sheet_name]["valid_rows"],
                "unique_ceps": stats[sheet_name]["unique_ceps"],
                "duplicate_extra_rows": stats[sheet_name]["duplicate_extra_rows"],
                "padded_rows": stats[sheet_name]["padded_rows"],
                "empty_or_invalid": stats[sheet_name]["empty_or_invalid"],
            }
            for sheet_name in SOURCE_SHEETS
        },
        "comparison": {
            "consolidated_unique": comparison["consolidated_unique"],
            "intersection": comparison["intersection"],
            "only_viamex": len(comparison["only_viamex"]),
            "only_unidade": len(comparison["only_unidade"]),
        },
        "verification": verification,
    })


if __name__ == "__main__":
    main()
