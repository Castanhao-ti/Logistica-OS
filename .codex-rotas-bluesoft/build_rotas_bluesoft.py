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
INPUT_PATH = OUTPUT_DIR / "mapa_unificado_rck_viamex.xlsx"
OUTPUT_PATH = OUTPUT_DIR / "rotas_bluesoft_rck_viamex_bairros_exclusivos.xlsx"
DOWNLOADS_DIR = Path.home() / "Downloads"
VIAMEX_BAIRROS_PATTERN = "Mapa de Atendimento Castanh*_bairros.xlsx"

HEADER_FILL = PatternFill("solid", fgColor="1F4E78")
SUBHEADER_FILL = PatternFill("solid", fgColor="D9EAF7")
WARN_FILL = PatternFill("solid", fgColor="FFF2CC")
ERROR_FILL = PatternFill("solid", fgColor="F4CCCC")
HEADER_FONT = Font(bold=True, color="FFFFFF")
SUBHEADER_FONT = Font(bold=True, color="1F1F1F")
CENTER = Alignment(horizontal="center", vertical="center")


def strip_accents(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", str(value))
    return "".join(ch for ch in normalized if not unicodedata.combining(ch))


def norm_key(value: str) -> str:
    text = strip_accents(value).upper()
    text = re.sub(r"[^A-Z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def slug(value: str, max_len: int = 28) -> str:
    text = strip_accents(value).upper()
    text = re.sub(r"[^A-Z0-9]+", "_", text).strip("_")
    text = re.sub(r"_+", "_", text)
    return text[:max_len].strip("_") or "NA"


def normalize_cep(value) -> str:
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())
    if not digits:
        return ""
    return digits.zfill(8)[:8]


def format_cep(cep: str) -> str:
    return f"{cep[:5]}-{cep[5:]}" if len(cep) == 8 else ""


def classify_macro(prefix: str) -> str:
    number = int(prefix)
    if 1000 <= number <= 5999:
        return "CAPITAL"
    if 6000 <= number <= 9999:
        return "GSP"
    if 11000 <= number <= 11999:
        return "LITORAL"
    if 12000 <= number <= 19999:
        return "INTERIOR"
    return "OUTROS"


def capital_region(prefix: str) -> str:
    number = int(prefix)
    if 1000 <= number <= 1599:
        return "CENTRO"
    if 1600 <= number <= 1999:
        return "CENTRO_EXPANDIDO"
    if 2000 <= number <= 2999:
        return "ZN"
    if 3000 <= number <= 3999:
        return "ZL"
    if 4000 <= number <= 4999:
        return "ZS"
    if 5000 <= number <= 5999:
        return "ZO"
    return "CAPITAL"


def first_part(value: str) -> str:
    parts = [part.strip() for part in str(value or "").split("|") if part.strip()]
    return parts[0] if parts else ""


def join_parts(values) -> str:
    return " | ".join(sorted({str(value).strip() for value in values if str(value).strip()}))


def has_multi_value(value: str) -> bool:
    return len([part for part in str(value or "").split("|") if part.strip()]) > 1


def normalize_unit(value: str) -> str:
    unit = str(value or "").strip()
    return "POA" if norm_key(unit) == "ITAQUA" else unit


def find_viamex_bairros_path() -> Path:
    matches = sorted(DOWNLOADS_DIR.glob(VIAMEX_BAIRROS_PATTERN), key=lambda item: item.stat().st_mtime, reverse=True)
    if not matches:
        raise FileNotFoundError(f"Arquivo de bairros da VIAMEX nao encontrado em {DOWNLOADS_DIR}")
    return matches[0]


def operational_region(prefix: str, city: str, viamex_region: str, rck_region: str = "") -> str:
    macro = classify_macro(prefix)
    if macro == "CAPITAL":
        return capital_region(prefix)
    if city and norm_key(first_part(city)) != "SAO PAULO":
        return slug(first_part(city), 24)
    if rck_region:
        return slug(rck_region, 24)
    if viamex_region:
        return slug(first_part(viamex_region), 24)
    return macro


def set_widths(ws, widths):
    for idx, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = width


def style_header(ws, row=1):
    for cell in ws[row]:
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = CENTER
    ws.freeze_panes = f"A{row + 1}"
    ws.auto_filter.ref = ws.dimensions


def style_subheader(ws, row):
    for cell in ws[row]:
        cell.fill = SUBHEADER_FILL
        cell.font = SUBHEADER_FONT
        cell.alignment = CENTER


def primary_counter_value(counter: Counter) -> str:
    for value, _count in counter.most_common():
        if value:
            return str(value)
    return ""


def build_description(row, seq_by_base):
    row["Bairro_Descricao"] = ""
    parts = [row["Macro_Regiao"], row["Regiao_Operacional"]]
    if row["Transportadora"] == "VIAMEX":
        row["Bairro_Descricao"] = primary_counter_value(row.get("Bairros", Counter()))
        if row["Bairro_Descricao"]:
            parts.append(row["Bairro_Descricao"])
    parts.append(row["Transportadora"])
    if row["Transportadora"] == "VIAMEX":
        parts.append(row["Unidade"])
    if row["Prazo"]:
        parts.append(row["Prazo"])
    base = "_".join(slug(part, 18) for part in parts if part)
    seq_by_base[base] += 1
    return f"{base}_{seq_by_base[base]:02d}", base


def rck_covers_cep(cep: str, rck_rows) -> bool:
    cep_number = int(cep)
    return any(int(row["cep_inicial"]) <= cep_number <= int(row["cep_final"]) for row in rck_rows)


def load_mapa_rows(rck_rows):
    source_path = find_viamex_bairros_path()
    wb = load_workbook(source_path, read_only=True, data_only=True)
    try:
        ws = wb["CEP_Unidade_Cidade_Bairro"]
        rows = ws.iter_rows(values_only=True)
        headers = [str(value) if value is not None else "" for value in next(rows)]
        idx = {header: pos for pos, header in enumerate(headers)}
        by_cep = defaultdict(lambda: {"units": set(), "original_units": set(), "cities": set(), "regions": set(), "bairros": set()})
        for raw in rows:
            cep = normalize_cep(raw[idx["CEP"]])
            if not cep:
                continue
            original_unit = str(raw[idx["Unidade"]] or "").strip()
            item = by_cep[cep]
            item["units"].add(normalize_unit(original_unit))
            item["original_units"].add(original_unit)
            item["cities"].add(str(raw[idx["Cidade"]] or "").strip())
            item["regions"].add(str(raw[idx["Regiao"]] or "").strip())
            item["bairros"].add(str(raw[idx["Bairro"]] or "").strip())

        result = []
        for cep, item in sorted(by_cep.items(), key=lambda pair: int(pair[0])):
            units = join_parts(item["units"])
            original_units = join_parts(item["original_units"])
            city = join_parts(item["cities"])
            viamex_region = join_parts(item["regions"])
            bairros = join_parts(item["bairros"])
            prefix = cep[:5]
            macro = classify_macro(prefix)
            regiao = operational_region(prefix, city, viamex_region)
            rck_atende = rck_covers_cep(cep, rck_rows)
            result.append(
                {
                    "cep": cep,
                    "prefix": prefix,
                    "transportadora": "VIAMEX",
                    "unidade": units,
                    "unidade_original": original_units,
                    "macro": macro,
                    "regiao": regiao,
                    "cidade": city,
                    "bairro": bairros,
                    "viamex_region": viamex_region,
                    "rck_atende": rck_atende,
                    "status_cobertura": "VIAMEX_E_RCK" if rck_atende else "SOMENTE_VIAMEX",
                    "conflito_unidade": has_multi_value(units),
                }
            )
        return result
    finally:
        wb.close()


def load_rck_rows():
    wb = load_workbook(INPUT_PATH, read_only=True, data_only=True)
    try:
        ws = wb["RCK_Faixas"]
        rows = ws.iter_rows(values_only=True)
        headers = [str(value) if value is not None else "" for value in next(rows)]
        idx = {header: pos for pos, header in enumerate(headers)}
        result = []
        for raw in rows:
            start = normalize_cep(raw[idx["CEP_Inicial"]])
            end = normalize_cep(raw[idx["CEP_Final"]])
            if not start or not end:
                continue
            prefix = start[:5]
            macro = classify_macro(prefix)
            rck_region = str(raw[idx["Regiao_RCK"]] or "")
            result.append(
                {
                    "cep_inicial": start,
                    "cep_final": end,
                    "prefix_start": start[:5],
                    "prefix_end": end[:5],
                    "macro": macro,
                    "regiao": operational_region(prefix, "", "", rck_region),
                    "rck_region": rck_region,
                    "status_faixa": str(raw[idx["Status_Faixa_Versus_VIAMEX"]] or ""),
                    "ceps_viamex_na_faixa": int(raw[idx["CEPs_VIAMEX_Na_Faixa"]] or 0),
                    "unidades_viamex_na_faixa": str(raw[idx["Unidades_VIAMEX_Na_Faixa"]] or ""),
                }
            )
        return result
    finally:
        wb.close()


def update_rck_overlaps(rck_rows, viamex_rows):
    viamex_index = [(int(row["cep"]), row["unidade"]) for row in viamex_rows]
    for rck_row in rck_rows:
        start = int(rck_row["cep_inicial"])
        end = int(rck_row["cep_final"])
        units = Counter()
        count = 0
        for cep_number, unit in viamex_index:
            if start <= cep_number <= end:
                count += 1
                for part in str(unit or "").split("|"):
                    clean = part.strip()
                    if clean:
                        units[clean] += 1
        rck_row["ceps_viamex_na_faixa"] = count
        rck_row["unidades_viamex_na_faixa"] = join_parts(units.keys())
    return rck_rows


def segment_viamex(rows):
    rows = sorted(rows, key=lambda item: int(item["cep"]))
    segments = []
    current = None
    previous_cep_number = None

    for row in rows:
        papel = "A_DEFINIR" if row["rck_atende"] else "PRINCIPAL"
        pronto = "NAO" if row["conflito_unidade"] or papel == "A_DEFINIR" else "SIM"
        motivo = ""
        if row["conflito_unidade"]:
            motivo = "CONFLITO_UNIDADE_VIAMEX"
        elif papel == "A_DEFINIR":
            motivo = "SOBREPOSICAO_COM_RCK"

        key = (
            row["transportadora"],
            row["unidade"],
            row["macro"],
            row["regiao"],
            row["viamex_region"],
            row["bairro"],
            papel,
            pronto,
            motivo,
        )
        cep_number = int(row["cep"])
        if not current or current["key"] != key:
            if current:
                segments.append(current)
            current = {
                "key": key,
                "Transportadora": "VIAMEX",
                "Unidade": row["unidade"],
                "Unidade_Original": row["unidade_original"],
                "Macro_Regiao": row["macro"],
                "Regiao_Operacional": row["regiao"],
                "Regiao_Transportadora": row["viamex_region"],
                "CEP_Inicial": row["cep"],
                "CEP_Final": row["cep"],
                "Papel_Rota": papel,
                "Pronto_Para_Cadastro": pronto,
                "Motivo_Revisao": motivo,
                "Status_Cobertura": row["status_cobertura"],
                "CEPs_Base": 1,
                "Maior_Lacuna_Interna": 0,
                "Cidades": Counter([row["cidade"]]),
                "Bairros": Counter([row["bairro"]]),
                "Prazo": "",
                "Gatilho_Contingencia": "",
                "Observacao": "",
            }
        else:
            gap = cep_number - previous_cep_number if previous_cep_number is not None else 0
            current["CEP_Final"] = row["cep"]
            current["CEPs_Base"] += 1
            current["Maior_Lacuna_Interna"] = max(current["Maior_Lacuna_Interna"], gap)
            current["Cidades"][row["cidade"]] += 1
            current["Bairros"][row["bairro"]] += 1
        previous_cep_number = cep_number

    if current:
        segments.append(current)
    return segments


def rows_rck(rck_rows):
    result = []
    for row in rck_rows:
        overlap = row["ceps_viamex_na_faixa"] > 0
        papel = "A_DEFINIR" if overlap else "PRINCIPAL"
        pronto = "NAO" if overlap else "SIM"
        motivo = "SOBREPOSICAO_COM_VIAMEX" if overlap else ""
        result.append(
            {
                "Transportadora": "RCK",
                "Unidade": "",
                "Unidade_Original": "",
                "Macro_Regiao": row["macro"],
                "Regiao_Operacional": row["regiao"],
                "Regiao_Transportadora": row["rck_region"],
                "CEP_Inicial": row["cep_inicial"],
                "CEP_Final": row["cep_final"],
                "Papel_Rota": papel,
                "Pronto_Para_Cadastro": pronto,
                "Motivo_Revisao": motivo,
                "Status_Cobertura": row["status_faixa"],
                "CEPs_Base": row["ceps_viamex_na_faixa"],
                "Maior_Lacuna_Interna": "",
                "Cidades": Counter(),
                "Bairros": Counter(),
                "Prazo": "",
                "Gatilho_Contingencia": "VOLUME_ACIMA_CAPACIDADE" if overlap else "",
                "Observacao": f'Unidades VIAMEX na faixa: {row["unidades_viamex_na_faixa"]}' if overlap else "",
            }
        )
    return result


def add_descriptions(route_rows):
    seq_by_base = Counter()
    for row in route_rows:
        desc, base = build_description(row, seq_by_base)
        row["Descricao_Bluesoft"] = desc
        row["Descricao_Base"] = base
    return route_rows


def mark_large_internal_gaps(route_rows, threshold=999):
    for row in route_rows:
        gap = row.get("Maior_Lacuna_Interna")
        if (
            row["Transportadora"] == "VIAMEX"
            and row["Pronto_Para_Cadastro"] == "SIM"
            and isinstance(gap, int)
            and gap > threshold
        ):
            row["Pronto_Para_Cadastro"] = "NAO"
            row["Motivo_Revisao"] = "LACUNA_INTERNA_GRANDE"
            row["Observacao"] = (
                f"Faixa compactada possui salto interno de {gap} numeros; "
                "validar antes de cadastrar no Bluesoft."
            )
    return route_rows


def create_route_rows():
    rck_rows = load_rck_rows()
    viamex_rows = load_mapa_rows(rck_rows)
    rck_rows = update_rck_overlaps(rck_rows, viamex_rows)
    route_rows = segment_viamex(viamex_rows) + rows_rck(rck_rows)
    route_rows = mark_large_internal_gaps(route_rows)
    route_rows = add_descriptions(route_rows)
    route_rows.sort(
        key=lambda row: (
            row["Pronto_Para_Cadastro"] != "SIM",
            row["Transportadora"],
            row["Macro_Regiao"],
            row["Regiao_Operacional"],
            row["Unidade"],
            row["CEP_Inicial"],
        )
    )
    return route_rows, viamex_rows, rck_rows


BLUESOFT_HEADERS = [
    "Transportadora",
    "Descricao",
    "Status_Ativo",
    "ZMRC",
    "CEP_Inicial",
    "CEP_Final",
]


def counter_summary(counter: Counter, limit: int = 8) -> str:
    values = [value for value, _count in counter.most_common(limit) if value]
    return " | ".join(values)


DETAIL_HEADERS = [
    *BLUESOFT_HEADERS,
    "Papel_Rota",
    "Pronto_Para_Cadastro",
    "Motivo_Revisao",
    "Macro_Regiao",
    "Regiao_Operacional",
    "Unidade_VIAMEX",
    "Unidade_Original_VIAMEX",
    "Regiao_Transportadora",
    "Cidades",
    "Bairros",
    "Bairro_Descricao",
    "Status_Cobertura",
    "CEPs_Base",
    "Maior_Lacuna_Interna",
    "Prazo",
    "Gatilho_Contingencia",
    "Observacao",
    "Descricao_Base",
]


def to_output_row(route):
    return [
        route["Transportadora"],
        route["Descricao_Bluesoft"],
        "SIM",
        "NAO",
        route["CEP_Inicial"],
        route["CEP_Final"],
        route["Papel_Rota"],
        route["Pronto_Para_Cadastro"],
        route["Motivo_Revisao"],
        route["Macro_Regiao"],
        route["Regiao_Operacional"],
        route["Unidade"],
        route["Unidade_Original"],
        route["Regiao_Transportadora"],
        counter_summary(route["Cidades"]),
        counter_summary(route["Bairros"]),
        route.get("Bairro_Descricao", ""),
        route["Status_Cobertura"],
        route["CEPs_Base"],
        route["Maior_Lacuna_Interna"],
        route["Prazo"],
        route["Gatilho_Contingencia"],
        route["Observacao"],
        route["Descricao_Base"],
    ]


def append_table(ws, headers, rows):
    ws.append(headers)
    for row in rows:
        ws.append(row)
    style_header(ws)


def write_resumo(wb, route_rows, viamex_rows, rck_rows):
    ws = wb.create_sheet("Resumo")
    set_widths(ws, [34, 18, 22, 22, 22, 22])
    ws.append(["Rotas Bluesoft - RCK + VIAMEX"])
    ws["A1"].fill = HEADER_FILL
    ws["A1"].font = HEADER_FONT
    ws.append([])
    ws.append(["Indicador", "Valor"])
    style_subheader(ws, 3)

    ready = [row for row in route_rows if row["Pronto_Para_Cadastro"] == "SIM"]
    review = [row for row in route_rows if row["Pronto_Para_Cadastro"] != "SIM"]
    rows = [
        ["Rotas prontas para copiar", len(ready)],
        ["Rotas para revisar antes de cadastrar", len(review)],
        ["Rotas VIAMEX prontas", sum(1 for row in ready if row["Transportadora"] == "VIAMEX")],
        ["Rotas RCK prontas", sum(1 for row in ready if row["Transportadora"] == "RCK")],
        ["Rotas com sobreposição/a definir", sum(1 for row in review if "SOBREPOSICAO" in row["Motivo_Revisao"])],
        ["Rotas com conflito de unidade VIAMEX", sum(1 for row in review if row["Motivo_Revisao"] == "CONFLITO_UNIDADE_VIAMEX")],
        ["Rotas com lacuna interna grande", sum(1 for row in review if row["Motivo_Revisao"] == "LACUNA_INTERNA_GRANDE")],
        ["CEPs VIAMEX de base", len(viamex_rows)],
        ["Faixas RCK de base", len(rck_rows)],
        ["CEPs VIAMEX com ITAQUA normalizado para POA", sum(1 for row in viamex_rows if row["unidade"] == "POA" and "ITAQUA" in row["unidade_original"])],
        ["Base VIAMEX usada", str(find_viamex_bairros_path())],
    ]
    for row in rows:
        ws.append(row)

    ws.append([])
    ws.append(["Recomendacao de uso", ""])
    style_subheader(ws, ws.max_row)
    guidance = [
        ["1", "Cole primeiro apenas a aba Cadastro_Bluesoft_Colar."],
        ["2", "Nao cadastre as linhas da aba Rotas_Revisar sem definir principal/contingencia e unidade."],
        ["3", "Preencha Prazo quando for conhecido; a descricao ja tem estrutura para prazo, mas veio em branco."],
        ["4", "A descricao usa sequencial, nao CEP, para evitar duplicidade de nome sem poluir o cadastro."],
    ]
    for row in guidance:
        ws.append(row)


def write_route_sheet(wb, name, rows, include_details=True):
    ws = wb.create_sheet(name)
    headers = DETAIL_HEADERS if include_details else BLUESOFT_HEADERS
    output_rows = []
    for route in rows:
        row = to_output_row(route)
        output_rows.append(row if include_details else row[: len(BLUESOFT_HEADERS)])
    append_table(ws, headers, output_rows)
    widths = [18, 48, 12, 10, 14, 14, 18, 18, 28, 14, 24, 24, 24, 28, 34, 38, 24, 28, 12, 16, 12, 28, 42, 42]
    set_widths(ws, widths[: len(headers)])

    if include_details:
        for data_row in range(2, ws.max_row + 1):
            pronto = ws.cell(data_row, DETAIL_HEADERS.index("Pronto_Para_Cadastro") + 1).value
            motivo = ws.cell(data_row, DETAIL_HEADERS.index("Motivo_Revisao") + 1).value
            fill = None
            if pronto != "SIM":
                fill = ERROR_FILL if motivo == "CONFLITO_UNIDADE_VIAMEX" else WARN_FILL
            if fill:
                for cell in ws[data_row]:
                    cell.fill = fill


def write_dicionario(wb):
    ws = wb.create_sheet("Dicionario")
    set_widths(ws, [28, 90])
    rows = [
        ["Campo", "Uso"],
        ["Transportadora", "Nome que deve ser selecionado/cadastrado no Bluesoft."],
        ["Descricao", "Descricao sugerida para a rota. Para VIAMEX inclui bairro predominante; nao inclui CEP e usa sequencial para evitar nomes repetidos."],
        ["Status_Ativo", "Sugestao para marcar a rota como ativa."],
        ["ZMRC", "Padrao NAO, ajuste se alguma rota precisar de ZMRC."],
        ["Papel_Rota", "PRINCIPAL quando nao ha alternativa conhecida; A_DEFINIR quando existe sobreposicao ou decisao pendente."],
        ["Pronto_Para_Cadastro", "SIM pode ser copiado; NAO exige decisao antes do cadastro."],
        ["Motivo_Revisao", "Indica sobreposicao ou conflito de unidade VIAMEX."],
        ["Macro_Regiao", "CAPITAL, GSP, LITORAL, INTERIOR ou OUTROS."],
        ["Regiao_Operacional", "Regiao/cidade usada para padronizar a descricao."],
        ["Unidade_VIAMEX", "Unidade de transferencia da VIAMEX; ITAQUA foi normalizada para POA conforme orientacao da transportadora."],
        ["Unidade_Original_VIAMEX", "Nome da unidade como veio na planilha da VIAMEX, para auditoria."],
        ["Regiao_Transportadora", "Regiao operacional informada pela VIAMEX."],
        ["Cidades", "Principais cidades contidas na faixa compactada."],
        ["Bairros", "Principais bairros contidos na faixa compactada, especialmente util na capital."],
        ["Bairro_Descricao", "Bairro predominante usado na descricao da rota VIAMEX."],
        ["Maior_Lacuna_Interna", "Maior salto entre CEPs da base dentro da faixa compactada; use para auditar faixas amplas."],
    ]
    for row in rows:
        ws.append(row)
    style_header(ws)


def write_validation(wb, route_rows):
    ws = wb.create_sheet("Validacao")
    set_widths(ws, [34, 18])
    desc_counts = Counter(row["Descricao_Bluesoft"] for row in route_rows)
    duplicate_desc = [desc for desc, count in desc_counts.items() if count > 1]
    invalid_ranges = [row for row in route_rows if int(row["CEP_Inicial"]) > int(row["CEP_Final"])]
    rows = [
        ["Check", "Resultado"],
        ["Descricoes duplicadas", len(duplicate_desc)],
        ["Faixas invalidas", len(invalid_ranges)],
        ["Linhas prontas", sum(1 for row in route_rows if row["Pronto_Para_Cadastro"] == "SIM")],
        ["Linhas revisar", sum(1 for row in route_rows if row["Pronto_Para_Cadastro"] != "SIM")],
        ["Revisar por lacuna interna grande", sum(1 for row in route_rows if row["Motivo_Revisao"] == "LACUNA_INTERNA_GRANDE")],
    ]
    for row in rows:
        ws.append(row)
    style_header(ws)


def save_workbook(route_rows, viamex_rows, rck_rows):
    wb = Workbook()
    wb.remove(wb.active)

    ready = [row for row in route_rows if row["Pronto_Para_Cadastro"] == "SIM"]
    review = [row for row in route_rows if row["Pronto_Para_Cadastro"] != "SIM"]
    viamex_routes = [row for row in route_rows if row["Transportadora"] == "VIAMEX"]
    rck_routes = [row for row in route_rows if row["Transportadora"] == "RCK"]

    write_resumo(wb, route_rows, viamex_rows, rck_rows)
    write_route_sheet(wb, "Cadastro_Bluesoft_Colar", ready, include_details=False)
    write_route_sheet(wb, "Cadastro_Bluesoft_Detalhado", ready, include_details=True)
    write_route_sheet(wb, "Rotas_Revisar", review, include_details=True)
    write_route_sheet(wb, "Rotas_VIAMEX", viamex_routes, include_details=True)
    write_route_sheet(wb, "Rotas_RCK", rck_routes, include_details=True)
    write_validation(wb, route_rows)
    write_dicionario(wb)

    wb.save(OUTPUT_PATH)


def verify_output():
    wb = load_workbook(OUTPUT_PATH, read_only=True, data_only=True)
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
    route_rows, viamex_rows, rck_rows = create_route_rows()
    save_workbook(route_rows, viamex_rows, rck_rows)
    verification = verify_output()
    print(
        {
            "output": str(OUTPUT_PATH),
            "sheets": {name: item["rows"] for name, item in verification.items()},
            "samples": {
                "Cadastro_Bluesoft_Colar": verification["Cadastro_Bluesoft_Colar"]["sample"],
                "Rotas_Revisar": verification["Rotas_Revisar"]["sample"],
                "Validacao": verification["Validacao"]["sample"],
            },
        }
    )


if __name__ == "__main__":
    main()
