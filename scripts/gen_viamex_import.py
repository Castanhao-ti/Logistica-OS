import pandas as pd
import json

df = pd.read_excel('outputs/CEPs_rck.xlsx', sheet_name='Viamex', dtype=str)
df = df[['CEP_min','CEP_max','Unidade','Cidade','Bairro']].dropna(subset=['CEP_min','CEP_max','Unidade'])

def js_str(v):
    if v is None or str(v).strip() in ('', 'nan'):
        return 'null'
    s = str(v).replace(chr(65533), '').strip()
    # Escape for JS single-quoted string
    s = s.replace('\\', '\\\\').replace("'", "\\'")
    return "'" + s + "'"

rows_js = []
for _, r in df.iterrows():
    parts = [
        js_str(r['CEP_min']),
        js_str(r['CEP_max']),
        js_str(r['Unidade']),
        js_str(r['Cidade']),
        js_str(r['Bairro']),
    ]
    rows_js.append('[' + ','.join(parts) + ']')

js_array = 'const rows=[' + ','.join(rows_js) + '];'

js_body = """
const BATCH=500,out=[];
for(let i=0;i<rows.length;i+=BATCH){
  const vals=rows.slice(i,i+BATCH).map(r=>{
    const e=v=>v==null?'NULL':"'"+(v+'').replace(/'/g,"\\\\'")+\"'\";
    return '('+e(r[0])+','+e(r[1])+','+e(r[2])+','+e(r[3])+','+e(r[4])+')';
  }).join(',');
  out.push({json:{sql:'INSERT INTO tms_viamex_cep_ranges(cep_start,cep_end,unit,cidade,bairro) VALUES '+vals}});
}
console.log('Batches:',out.length,'Total rows:',rows.length);
return out;"""

full_code = js_array + js_body
print(f'Code node size: {len(full_code)} chars ({len(full_code)//1024}KB)')

with open('/tmp/import_code_v2.js', 'w', encoding='utf-8') as f:
    f.write(full_code)

# Also save the code as JSON string for embedding in workflow
with open('/tmp/import_code_v2.json', 'w', encoding='utf-8') as f:
    json.dump(full_code, f)

print('Saved')
# Show sample
print('Sample (first 300 chars):')
print(full_code[:300])
