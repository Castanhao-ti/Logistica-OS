from __future__ import annotations

import html
import json
import math
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

from openpyxl import load_workbook


PROJECT_DIR = Path(__file__).resolve().parents[1]
OUTPUT_DIR = PROJECT_DIR / "outputs"
ROUTES_PATH = OUTPUT_DIR / "rotas_bluesoft_rck_viamex_bairros_exclusivos.xlsx"
DOWNLOADS_DIR = Path.home() / "Downloads"
VIAMEX_BAIRROS_PATTERN = "Mapa de Atendimento Castanh*_bairros.xlsx"
SOURCE_PATH = Path(r"C:\Users\Rodolfo\Downloads\Mapa de Atendimento Castanhão.xlsx")
OUTPUT_PATH = OUTPUT_DIR / "mapa_rotas_bairros_exclusivos.html"


SP_CENTER = (-23.552, -46.633)

CAPITAL_COORDS = {
    "CENTRO": (-23.5489, -46.6388),
    "CENTRO_EXPANDIDO": (-23.5596, -46.6424),
    "ZN": (-23.4708, -46.6256),
    "ZL": (-23.5368, -46.5102),
    "ZS": (-23.6505, -46.6699),
    "ZO": (-23.5655, -46.7098),
    "CAPITAL": (-23.552, -46.633),
}

MACRO_FALLBACK = {
    "CAPITAL": (-23.552, -46.633),
    "GSP": (-23.548, -46.758),
    "LITORAL": (-24.008, -46.412),
    "INTERIOR": (-22.905, -47.061),
    "OUTROS": (-23.552, -46.633),
}

MANUAL_CITY_COORDS = {
    "SAO PAULO": (-23.552, -46.633),
    "SANTOS": (-23.9608, -46.3336),
    "SAO VICENTE": (-23.9634, -46.3919),
    "PRAIA GRANDE": (-24.0084, -46.4121),
    "GUARUJA": (-23.9931, -46.2564),
    "BERTIOGA": (-23.8544, -46.1386),
    "CUBATAO": (-23.8955, -46.4253),
    "REGISTRO": (-24.4979, -47.8449),
    "JUNDIAI": (-23.1857, -46.8978),
    "BRAGANCA PAULISTA": (-22.9527, -46.5419),
    "CAMPINAS": (-22.9056, -47.0608),
    "SOROCABA": (-23.5015, -47.4526),
    "SAO BERNARDO DO CAMPO": (-23.6914, -46.5646),
    "SANTO ANDRE": (-23.6639, -46.5383),
    "DIADEMA": (-23.6865, -46.6234),
    "OSASCO": (-23.5324, -46.7916),
    "GUARULHOS": (-23.4538, -46.5333),
    "COTIA": (-23.6022, -46.9190),
    "ITAPECERICA DA SERRA": (-23.7161, -46.8572),
    "MOGI DAS CRUZES": (-23.5205, -46.1854),
    "ITAQUAQUECETUBA": (-23.4835, -46.3457),
    "SUZANO": (-23.5425, -46.3108),
    "BARUERI": (-23.5057, -46.8790),
    "CARAPICUIBA": (-23.5235, -46.8407),
    "TABOAO DA SERRA": (-23.6019, -46.7526),
    "MAIRIPORA": (-23.3171, -46.5897),
}


def strip_accents(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", str(value or ""))
    return "".join(ch for ch in normalized if not unicodedata.combining(ch))


def norm_key(value: str) -> str:
    text = strip_accents(value).upper()
    text = re.sub(r"[^A-Z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def parse_coord(value):
    raw = str(value or "").strip().replace(",", ".")
    if not raw:
        return None
    try:
        num = float(raw)
    except ValueError:
        return None
    if abs(num) > 180:
        digits = str(abs(int(num)))
        if len(digits) >= 6:
            div = 10000
        elif len(digits) == 5:
            div = 1000
        else:
            div = 100
        num = num / div
    return num


def find_source_path():
    matches = sorted(DOWNLOADS_DIR.glob(VIAMEX_BAIRROS_PATTERN), key=lambda item: item.stat().st_mtime, reverse=True)
    return matches[0] if matches else SOURCE_PATH


def load_city_coords():
    coords = {norm_key(city): pair for city, pair in MANUAL_CITY_COORDS.items()}
    source_path = find_source_path()
    if not source_path.exists():
        return coords
    wb = load_workbook(source_path, read_only=True, data_only=True)
    try:
        if "JMK (inativo)" not in wb.sheetnames:
            return coords
        ws = wb["JMK (inativo)"]
        rows = ws.iter_rows(values_only=True)
        headers = [str(value) if value is not None else "" for value in next(rows)]
        city_idx = 3 if len(headers) > 3 else 0
        lat_idx = 7
        lon_idx = 8
        for row in rows:
            city = row[city_idx] if len(row) > city_idx else None
            lat = parse_coord(row[lat_idx] if len(row) > lat_idx else None)
            lon = parse_coord(row[lon_idx] if len(row) > lon_idx else None)
            if city and lat and lon and -35 <= lat <= -19 and -53 <= lon <= -44:
                coords.setdefault(norm_key(city), (lat, lon))
        return coords
    finally:
        wb.close()


def load_routes():
    wb = load_workbook(ROUTES_PATH, read_only=True, data_only=True)
    routes = []
    try:
        for sheet_name in ["Cadastro_Bluesoft_Detalhado", "Rotas_Revisar"]:
            ws = wb[sheet_name]
            rows = ws.iter_rows(values_only=True)
            headers = [str(value) if value is not None else "" for value in next(rows)]
            idx = {header: pos for pos, header in enumerate(headers)}
            for row in rows:
                routes.append(
                    {
                        "sheet": sheet_name,
                        "transportadora": str(row[idx["Transportadora"]] or ""),
                        "descricao": str(row[idx["Descricao"]] or ""),
                        "cep_inicial": str(row[idx["CEP_Inicial"]] or "").zfill(8),
                        "cep_final": str(row[idx["CEP_Final"]] or "").zfill(8),
                        "papel": str(row[idx["Papel_Rota"]] or ""),
                        "pronto": str(row[idx["Pronto_Para_Cadastro"]] or ""),
                        "motivo": str(row[idx["Motivo_Revisao"]] or ""),
                        "macro": str(row[idx["Macro_Regiao"]] or ""),
                        "regiao": str(row[idx["Regiao_Operacional"]] or ""),
                        "unidade": str(row[idx["Unidade_VIAMEX"]] or ""),
                        "regiao_transportadora": str(row[idx["Regiao_Transportadora"]] or ""),
                        "status_cobertura": str(row[idx["Status_Cobertura"]] or ""),
                        "ceps_base": int(row[idx["CEPs_Base"]] or 0),
                        "maior_lacuna": row[idx["Maior_Lacuna_Interna"]] or "",
                        "observacao": str(row[idx["Observacao"]] or ""),
                    }
                )
        return routes
    finally:
        wb.close()


def infer_coord(route, city_coords, counts_by_coord):
    candidates = []
    if route["macro"] == "CAPITAL":
        candidates.append(route["regiao"])
    candidates.extend(
        [
            route["regiao"],
            route["regiao_transportadora"],
            route["unidade"],
            route["macro"],
        ]
    )

    for candidate in candidates:
        key = norm_key(candidate.replace("_", " "))
        if key in CAPITAL_COORDS:
            base = CAPITAL_COORDS[key]
            return jitter(base, route, counts_by_coord), "zona-capital"
        if key in city_coords:
            return jitter(city_coords[key], route, counts_by_coord), "cidade"

    base = MACRO_FALLBACK.get(route["macro"], SP_CENTER)
    return jitter(base, route, counts_by_coord), "fallback-macro"


def jitter(base, route, counts_by_coord):
    key = (round(base[0], 4), round(base[1], 4), route["transportadora"], route["unidade"] or "RCK")
    counts_by_coord[key] += 1
    i = counts_by_coord[key] - 1
    if i == 0:
        return base
    angle = i * 2.399963229728653
    radius = min(0.012 + 0.0025 * math.sqrt(i), 0.055)
    return (base[0] + math.sin(angle) * radius, base[1] + math.cos(angle) * radius)


def palette_for(route):
    if route["pronto"] != "SIM":
        if route["motivo"] == "CONFLITO_UNIDADE_VIAMEX":
            return "#B42318"
        if route["motivo"] == "LACUNA_INTERNA_GRANDE":
            return "#B76E00"
        return "#6B7280"
    if route["transportadora"] == "RCK":
        return "#1E6B47"
    unit = norm_key(route["unidade"])
    colors = {
        "OSASCO": "#2553B8",
        "POA": "#7C3AED",
        "DIADEMA": "#D9480F",
        "ITAPECERICA DA SERRA": "#0F766E",
        "PRAIA GRANDE": "#0284C7",
        "REGISTRO": "#92400E",
    }
    return colors.get(unit, "#334155")


def build_map_data():
    city_coords = load_city_coords()
    routes = load_routes()
    counts_by_coord = Counter()
    items = []
    for seq, route in enumerate(routes, start=1):
        (lat, lon), source = infer_coord(route, city_coords, counts_by_coord)
        cep_span = max(1, int(route["cep_final"]) - int(route["cep_inicial"]) + 1)
        radius = max(5, min(22, 4 + math.log10(max(route["ceps_base"], 1) + 1) * 5))
        items.append(
            {
                "id": seq,
                "lat": round(lat, 6),
                "lng": round(lon, 6),
                "coordSource": source,
                "transportadora": route["transportadora"],
                "descricao": route["descricao"],
                "cepInicial": route["cep_inicial"],
                "cepFinal": route["cep_final"],
                "cepInicialFmt": f'{route["cep_inicial"][:5]}-{route["cep_inicial"][5:]}',
                "cepFinalFmt": f'{route["cep_final"][:5]}-{route["cep_final"][5:]}',
                "papel": route["papel"],
                "pronto": route["pronto"],
                "motivo": route["motivo"] or "OK",
                "macro": route["macro"],
                "regiao": route["regiao"],
                "unidade": route["unidade"] or "SEM_UNIDADE",
                "regiaoTransportadora": route["regiao_transportadora"],
                "statusCobertura": route["status_cobertura"],
                "cepsBase": route["ceps_base"],
                "cepSpan": cep_span,
                "maiorLacuna": route["maior_lacuna"],
                "observacao": route["observacao"],
                "color": palette_for(route),
                "radius": round(radius, 1),
            }
        )
    return items


def build_html(routes):
    stats = {
        "total": len(routes),
        "ready": sum(1 for route in routes if route["pronto"] == "SIM"),
        "review": sum(1 for route in routes if route["pronto"] != "SIM"),
        "rck": sum(1 for route in routes if route["transportadora"] == "RCK"),
        "viamex": sum(1 for route in routes if route["transportadora"] == "VIAMEX"),
    }
    options = {
        "transportadoras": sorted({route["transportadora"] for route in routes}),
        "unidades": sorted({route["unidade"] for route in routes}),
        "macros": sorted({route["macro"] for route in routes}),
        "motivos": sorted({route["motivo"] for route in routes}),
    }
    data_json = json.dumps(routes, ensure_ascii=False, separators=(",", ":"))
    stats_json = json.dumps(stats, ensure_ascii=False)
    options_json = json.dumps(options, ensure_ascii=False)
    return f"""<!doctype html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Mapa de Rotas - Castanhão</title>
  <link rel="preconnect" href="https://unpkg.com">
  <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
  <style>
    :root {{
      --ink: #172033;
      --muted: #687386;
      --line: #d9e0e8;
      --panel: #f7f9fb;
      --paper: #ffffff;
      --blue: #2553b8;
      --green: #1e6b47;
      --warn: #b76e00;
      --danger: #b42318;
      --shadow: 0 18px 55px rgba(23, 32, 51, 0.13);
    }}
    * {{ box-sizing: border-box; }}
    .leaflet-container {{
      overflow: hidden;
      position: relative;
      outline-style: none;
      background: #d9e3ed;
    }}
    .leaflet-pane,
    .leaflet-tile,
    .leaflet-marker-icon,
    .leaflet-marker-shadow,
    .leaflet-tile-container,
    .leaflet-pane > svg,
    .leaflet-pane > canvas,
    .leaflet-zoom-box,
    .leaflet-image-layer,
    .leaflet-layer {{
      position: absolute;
      left: 0;
      top: 0;
    }}
    .leaflet-tile,
    .leaflet-marker-icon,
    .leaflet-marker-shadow {{
      user-select: none;
      -webkit-user-drag: none;
    }}
    .leaflet-container img {{ max-width: none !important; }}
    .leaflet-control-container .leaflet-top,
    .leaflet-control-container .leaflet-bottom {{
      position: absolute;
      z-index: 1000;
      pointer-events: none;
    }}
    .leaflet-top {{ top: 0; }}
    .leaflet-right {{ right: 0; }}
    .leaflet-bottom {{ bottom: 0; }}
    .leaflet-left {{ left: 0; }}
    .leaflet-control {{ position: relative; z-index: 1000; pointer-events: auto; float: left; clear: both; }}
    .leaflet-right .leaflet-control {{ float: right; }}
    .leaflet-top .leaflet-control {{ margin-top: 10px; }}
    .leaflet-left .leaflet-control {{ margin-left: 10px; }}
    .leaflet-right .leaflet-control {{ margin-right: 10px; }}
    .leaflet-bottom .leaflet-control {{ margin-bottom: 10px; }}
    .leaflet-popup-pane {{ z-index: 700; }}
    .leaflet-marker-pane {{ z-index: 600; }}
    .leaflet-tooltip-pane {{ z-index: 650; }}
    .leaflet-tile-pane {{ z-index: 200; }}
    .leaflet-overlay-pane {{ z-index: 400; }}
    .leaflet-popup {{
      position: absolute;
      text-align: center;
      margin-bottom: 20px;
    }}
    .leaflet-popup-content-wrapper {{
      background: #fff;
      border-radius: 7px;
      box-shadow: 0 4px 18px rgba(0,0,0,.20);
      padding: 1px;
      text-align: left;
    }}
    .leaflet-popup-content {{ margin: 13px 16px; line-height: 1.4; }}
    .leaflet-popup-tip-container {{ display: none; }}
    body {{
      margin: 0;
      color: var(--ink);
      background: #e9edf2;
      font-family: "Aptos", "Segoe UI", sans-serif;
      letter-spacing: 0;
    }}
    .shell {{
      display: grid;
      grid-template-columns: 388px minmax(0, 1fr);
      height: 100vh;
      overflow: hidden;
    }}
    aside {{
      background: var(--paper);
      border-right: 1px solid var(--line);
      padding: 18px 18px 14px;
      overflow-y: auto;
      max-height: 100vh;
      box-shadow: 8px 0 28px rgba(23, 32, 51, 0.06);
      z-index: 500;
    }}
    .brand {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      margin-bottom: 14px;
    }}
    h1 {{
      margin: 0;
      font-size: 20px;
      line-height: 1.1;
      font-weight: 800;
    }}
    .updated {{
      color: var(--muted);
      font-size: 12px;
      margin-top: 4px;
    }}
    .badge {{
      border: 1px solid #b8c6d8;
      border-radius: 4px;
      padding: 6px 8px;
      color: #2a405e;
      background: #edf3f8;
      font-size: 12px;
      font-weight: 700;
      white-space: nowrap;
    }}
    .stats {{
      display: grid;
      grid-template-columns: repeat(2, 1fr);
      gap: 8px;
      margin: 14px 0 16px;
    }}
    .stat {{
      border: 1px solid var(--line);
      border-radius: 6px;
      padding: 10px;
      background: #fbfcfd;
      min-height: 58px;
    }}
    .stat strong {{
      display: block;
      font-size: 21px;
      line-height: 1;
      margin-bottom: 5px;
    }}
    .stat span {{
      color: var(--muted);
      font-size: 12px;
    }}
    .section {{
      border-top: 1px solid var(--line);
      padding-top: 14px;
      margin-top: 14px;
    }}
    .section-title {{
      font-size: 12px;
      text-transform: uppercase;
      font-weight: 800;
      color: #3b4b62;
      margin-bottom: 9px;
    }}
    .control {{
      display: grid;
      gap: 7px;
      margin-bottom: 11px;
    }}
    label {{
      font-size: 12px;
      color: var(--muted);
      font-weight: 700;
    }}
    input, select {{
      width: 100%;
      height: 38px;
      border: 1px solid #c6d0dc;
      border-radius: 5px;
      background: #fff;
      color: var(--ink);
      padding: 0 10px;
      font-size: 14px;
      outline: none;
    }}
    input:focus, select:focus {{ border-color: #2553b8; box-shadow: 0 0 0 3px rgba(37, 83, 184, 0.12); }}
    .toggle-grid {{
      display: grid;
      grid-template-columns: repeat(2, 1fr);
      gap: 7px;
    }}
    .toggle {{
      display: flex;
      align-items: center;
      gap: 7px;
      height: 34px;
      border: 1px solid var(--line);
      border-radius: 5px;
      padding: 0 8px;
      font-size: 13px;
      color: #2c3a4e;
      background: #fff;
    }}
    .toggle input {{ width: 14px; height: 14px; padding: 0; }}
    .buttons {{
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 8px;
      margin-top: 12px;
    }}
    button {{
      height: 36px;
      border: 1px solid #b8c6d8;
      border-radius: 5px;
      background: #fff;
      color: #25364c;
      font-weight: 800;
      cursor: pointer;
    }}
    button.primary {{
      background: #172033;
      color: #fff;
      border-color: #172033;
    }}
    #map {{
      height: 100vh;
      min-height: 0;
      width: 100%;
    }}
    .results {{
      display: grid;
      gap: 8px;
      max-height: 300px;
      overflow-y: auto;
      padding-right: 4px;
    }}
    .route-card {{
      border: 1px solid var(--line);
      border-left: 5px solid var(--blue);
      border-radius: 6px;
      padding: 9px 10px;
      background: #fff;
      cursor: pointer;
    }}
    .route-card:hover {{ border-color: #9aabc0; }}
    .route-card strong {{
      display: block;
      font-size: 12px;
      line-height: 1.25;
      word-break: break-word;
    }}
    .route-card span {{
      display: block;
      color: var(--muted);
      font-size: 12px;
      margin-top: 4px;
    }}
    .legend {{
      position: absolute;
      right: 18px;
      bottom: 22px;
      z-index: 700;
      width: 245px;
      background: rgba(255, 255, 255, 0.96);
      border: 1px solid var(--line);
      border-radius: 7px;
      padding: 12px;
      box-shadow: var(--shadow);
    }}
    .legend-title {{
      font-size: 12px;
      font-weight: 800;
      margin-bottom: 8px;
      text-transform: uppercase;
      color: #3b4b62;
    }}
    .legend-row {{
      display: flex;
      align-items: center;
      gap: 8px;
      font-size: 12px;
      color: #314156;
      margin: 7px 0;
    }}
    .dot {{
      width: 12px;
      height: 12px;
      border-radius: 999px;
      border: 2px solid #fff;
      box-shadow: 0 0 0 1px rgba(23, 32, 51, .25);
      flex: 0 0 auto;
    }}
    .leaflet-popup-content {{
      font-family: "Aptos", "Segoe UI", sans-serif;
      min-width: 260px;
    }}
    .popup-title {{
      font-weight: 850;
      font-size: 14px;
      color: var(--ink);
      margin-bottom: 7px;
    }}
    .popup-grid {{
      display: grid;
      grid-template-columns: 92px 1fr;
      gap: 4px 9px;
      font-size: 12px;
    }}
    .popup-grid b {{ color: #536174; }}
    .notice {{
      color: var(--muted);
      font-size: 12px;
      line-height: 1.35;
    }}
    @media (max-width: 900px) {{
      .shell {{ grid-template-columns: 1fr; height: auto; overflow: visible; }}
      aside {{ max-height: none; }}
      #map {{ height: 72vh; min-height: 420px; }}
      .legend {{ position: static; width: auto; margin: 12px; }}
    }}
  </style>
</head>
<body>
  <div class="shell">
    <aside>
      <div class="brand">
        <div>
          <h1>Mapa de Rotas</h1>
          <div class="updated">RCK + VIAMEX | pontos por rota Bluesoft</div>
        </div>
        <div class="badge">Operacional</div>
      </div>
      <div class="stats">
        <div class="stat"><strong id="statVisible">0</strong><span>rotas visíveis</span></div>
        <div class="stat"><strong>{stats["total"]}</strong><span>rotas no mapa</span></div>
        <div class="stat"><strong>{stats["ready"]}</strong><span>prontas</span></div>
        <div class="stat"><strong>{stats["review"]}</strong><span>em revisão</span></div>
      </div>

      <div class="section">
        <div class="section-title">Filtros</div>
        <div class="control">
          <label for="search">Buscar rota, CEP ou região</label>
          <input id="search" placeholder="01017000, OSASCO, RCK..." />
        </div>
        <div class="control">
          <label for="transportadora">Transportadora</label>
          <select id="transportadora"></select>
        </div>
        <div class="control">
          <label for="unidade">Unidade</label>
          <select id="unidade"></select>
        </div>
        <div class="control">
          <label for="macro">Macro região</label>
          <select id="macro"></select>
        </div>
        <div class="control">
          <label for="motivo">Status / motivo</label>
          <select id="motivo"></select>
        </div>
        <div class="toggle-grid">
          <label class="toggle"><input type="checkbox" id="onlyReady" /> Só prontas</label>
          <label class="toggle"><input type="checkbox" id="onlyReview" /> Só revisão</label>
        </div>
        <div class="buttons">
          <button class="primary" id="fit">Enquadrar</button>
          <button id="reset">Limpar filtros</button>
        </div>
      </div>

      <div class="section">
        <div class="section-title">Rotas filtradas</div>
        <div class="results" id="results"></div>
      </div>
      <div class="section notice">
        A localização é aproximada por cidade, zona da capital ou macro região. Use o Excel como fonte oficial para cadastro de CEP; o mapa serve para análise visual.
      </div>
    </aside>
    <main style="position:relative">
      <div id="map"></div>
      <div class="legend">
        <div class="legend-title">Legenda</div>
        <div class="legend-row"><span class="dot" style="background:#2553B8"></span>VIAMEX OSASCO</div>
        <div class="legend-row"><span class="dot" style="background:#7C3AED"></span>VIAMEX POA</div>
        <div class="legend-row"><span class="dot" style="background:#D9480F"></span>VIAMEX DIADEMA</div>
        <div class="legend-row"><span class="dot" style="background:#1E6B47"></span>RCK pronta</div>
        <div class="legend-row"><span class="dot" style="background:#6B7280"></span>Sobreposição / decisão</div>
        <div class="legend-row"><span class="dot" style="background:#B42318"></span>Conflito de unidade</div>
        <div class="legend-row"><span class="dot" style="background:#B76E00"></span>Lacuna interna grande</div>
      </div>
    </main>
  </div>

  <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
  <script>
    const ROUTES = {data_json};
    const OPTIONS = {options_json};
    const STATS = {stats_json};
    window.ROUTES = ROUTES;
    window.MAP_STATS = STATS;
    const map = L.map('map', {{ preferCanvas: true }}).setView([-23.55, -46.64], 9);
    window.mapRef = map;
    L.tileLayer('https://{{s}}.tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png', {{
      maxZoom: 18,
      attribution: '&copy; OpenStreetMap'
    }}).addTo(map);
    const layer = L.layerGroup().addTo(map);
    const markers = new Map();
    const controls = {{
      search: document.getElementById('search'),
      transportadora: document.getElementById('transportadora'),
      unidade: document.getElementById('unidade'),
      macro: document.getElementById('macro'),
      motivo: document.getElementById('motivo'),
      onlyReady: document.getElementById('onlyReady'),
      onlyReview: document.getElementById('onlyReview'),
    }};

    function fillSelect(select, values, allLabel) {{
      select.innerHTML = '';
      const all = document.createElement('option');
      all.value = '';
      all.textContent = allLabel;
      select.appendChild(all);
      values.forEach(value => {{
        const opt = document.createElement('option');
        opt.value = value;
        opt.textContent = value;
        select.appendChild(opt);
      }});
    }}
    fillSelect(controls.transportadora, OPTIONS.transportadoras, 'Todas');
    fillSelect(controls.unidade, OPTIONS.unidades, 'Todas');
    fillSelect(controls.macro, OPTIONS.macros, 'Todas');
    fillSelect(controls.motivo, OPTIONS.motivos, 'Todos');

    function routeText(route) {{
      return [
        route.descricao, route.transportadora, route.unidade, route.macro,
        route.regiao, route.regiaoTransportadora, route.cepInicial,
        route.cepFinal, route.motivo, route.statusCobertura
      ].join(' ').toUpperCase();
    }}

    function matches(route) {{
      const query = controls.search.value.trim().toUpperCase().replace(/\\D/g, '') || controls.search.value.trim().toUpperCase();
      if (query && !routeText(route).includes(query)) return false;
      if (controls.transportadora.value && route.transportadora !== controls.transportadora.value) return false;
      if (controls.unidade.value && route.unidade !== controls.unidade.value) return false;
      if (controls.macro.value && route.macro !== controls.macro.value) return false;
      if (controls.motivo.value && route.motivo !== controls.motivo.value) return false;
      if (controls.onlyReady.checked && route.pronto !== 'SIM') return false;
      if (controls.onlyReview.checked && route.pronto === 'SIM') return false;
      return true;
    }}

    function popup(route) {{
      return `<div class="popup-title">${{route.descricao}}</div>
        <div class="popup-grid">
          <b>Transport.</b><span>${{route.transportadora}}</span>
          <b>Unidade</b><span>${{route.unidade}}</span>
          <b>CEP</b><span>${{route.cepInicialFmt}} a ${{route.cepFinalFmt}}</span>
          <b>Macro</b><span>${{route.macro}}</span>
          <b>Região</b><span>${{route.regiao}}</span>
          <b>Status</b><span>${{route.pronto === 'SIM' ? 'Pronta' : route.motivo}}</span>
          <b>Base</b><span>${{route.cepsBase}} CEPs</span>
          <b>Fonte geo</b><span>${{route.coordSource}}</span>
        </div>`;
    }}

    function render() {{
      layer.clearLayers();
      markers.clear();
      const filtered = ROUTES.filter(matches);
      const bounds = [];
      filtered.forEach(route => {{
        const marker = L.circleMarker([route.lat, route.lng], {{
          radius: route.radius,
          color: '#ffffff',
          weight: 1.5,
          fillColor: route.color,
          fillOpacity: route.pronto === 'SIM' ? 0.78 : 0.58,
        }}).bindPopup(popup(route));
        marker.on('mouseover', () => marker.setStyle({{ weight: 3, fillOpacity: 0.95 }}));
        marker.on('mouseout', () => marker.setStyle({{ weight: 1.5, fillOpacity: route.pronto === 'SIM' ? 0.78 : 0.58 }}));
        marker.addTo(layer);
        markers.set(route.id, marker);
        bounds.push([route.lat, route.lng]);
      }});
      document.getElementById('statVisible').textContent = filtered.length.toLocaleString('pt-BR');
      renderResults(filtered);
      return bounds;
    }}

    function renderResults(routes) {{
      const box = document.getElementById('results');
      box.innerHTML = '';
      routes.slice(0, 80).forEach(route => {{
        const card = document.createElement('div');
        card.className = 'route-card';
        card.style.borderLeftColor = route.color;
        card.innerHTML = `<strong>${{route.descricao}}</strong><span>${{route.cepInicialFmt}} a ${{route.cepFinalFmt}} · ${{route.unidade}} · ${{route.pronto === 'SIM' ? 'pronta' : route.motivo}}</span>`;
        card.addEventListener('click', () => {{
          const marker = markers.get(route.id);
          if (marker) {{
            map.setView([route.lat, route.lng], 12);
            marker.openPopup();
          }}
        }});
        box.appendChild(card);
      }});
      if (routes.length > 80) {{
        const note = document.createElement('div');
        note.className = 'notice';
        note.textContent = `Mostrando 80 de ${{routes.length.toLocaleString('pt-BR')}} rotas filtradas. Refine os filtros para localizar uma rota específica.`;
        box.appendChild(note);
      }}
    }}

    function fitVisible() {{
      const bounds = render();
      if (bounds.length) map.fitBounds(bounds, {{ padding: [30, 30], maxZoom: 11 }});
    }}

    Object.values(controls).forEach(control => control.addEventListener('input', render));
    controls.onlyReady.addEventListener('change', () => {{ if (controls.onlyReady.checked) controls.onlyReview.checked = false; render(); }});
    controls.onlyReview.addEventListener('change', () => {{ if (controls.onlyReview.checked) controls.onlyReady.checked = false; render(); }});
    document.getElementById('fit').addEventListener('click', fitVisible);
    document.getElementById('reset').addEventListener('click', () => {{
      controls.search.value = '';
      controls.transportadora.value = '';
      controls.unidade.value = '';
      controls.macro.value = '';
      controls.motivo.value = '';
      controls.onlyReady.checked = false;
      controls.onlyReview.checked = false;
      fitVisible();
    }});
    fitVisible();
    window.addEventListener('load', () => {{
      setTimeout(() => {{
        map.invalidateSize();
        fitVisible();
      }}, 350);
    }});
  </script>
</body>
</html>"""


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    routes = build_map_data()
    html_text = build_html(routes)
    OUTPUT_PATH.write_text(html_text, encoding="utf-8")
    by_source = Counter(route["coordSource"] for route in routes)
    by_ready = Counter(route["pronto"] for route in routes)
    by_transportadora = Counter(route["transportadora"] for route in routes)
    print(
        json.dumps(
            {
                "output": str(OUTPUT_PATH),
                "routes": len(routes),
                "coord_source": by_source,
                "ready": by_ready,
                "transportadora": by_transportadora,
                "html_bytes": OUTPUT_PATH.stat().st_size,
            },
            ensure_ascii=False,
            indent=2,
            default=dict,
        )
    )


if __name__ == "__main__":
    main()
