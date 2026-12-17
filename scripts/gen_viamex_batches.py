import pandas as pd
import json
import os

df = pd.read_excel('outputs/CEPs_rck.xlsx', sheet_name='Viamex', dtype=str)
df = df[['CEP_min','CEP_max','Unidade','Cidade','Bairro']].dropna(subset=['CEP_min','CEP_max','Unidade'])

def sql_str(v):
    if v is None or str(v).strip() in ('', 'nan'):
        return 'NULL'
    s = str(v).replace(chr(65533), '').strip()
    s = s.replace("'", "''")
    return "'" + s + "'"

rows = df[['CEP_min','CEP_max','Unidade','Cidade','Bairro']].values.tolist()

BATCH = 500
os.makedirs('/tmp/viamex_sql_batches', exist_ok=True)
n_batches = 0
for i in range(0, len(rows), BATCH):
    chunk = rows[i:i+BATCH]
    vals = []
    for r in chunk:
        vals.append('(' + ','.join(sql_str(x) for x in r) + ')')
    sql = 'INSERT INTO tms_viamex_cep_ranges(cep_start,cep_end,unit,cidade,bairro) VALUES ' + ','.join(vals)
    fname = f'/tmp/viamex_sql_batches/batch_{n_batches:03d}.json'
    with open(fname, 'w', encoding='utf-8') as f:
        json.dump({'sql': sql}, f, ensure_ascii=False)
    n_batches += 1

print(f'Generated {n_batches} batches, total rows: {len(rows)}')
