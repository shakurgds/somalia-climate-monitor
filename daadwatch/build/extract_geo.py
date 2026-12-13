import json, sys
NE='/home/claude/nvkelso/natural-earth-vector/geojson/'
def rnd(c,n=3):
    if isinstance(c[0],(int,float)): return [round(c[0],n),round(c[1],n)]
    return [rnd(x,n) for x in c]
adm1=json.load(open(NE+'ne_10m_admin_1_states_provinces.geojson'))
som=[f for f in adm1['features'] if f['properties'].get('adm0_a3') in ('SOM','SOL')]
print('admin1 features', len(som), [f['properties']['name'] for f in som])
out1={'type':'FeatureCollection','features':[{'type':'Feature','properties':{'name':f['properties']['name'],'adm0':f['properties']['adm0_a3']},'geometry':{'type':f['geometry']['type'],'coordinates':rnd(f['geometry']['coordinates'])}} for f in som]}
riv=json.load(open(NE+'ne_10m_rivers_lake_centerlines.geojson'))
keep=[]
for f in riv['features']:
    n=(f['properties'].get('name') or '')+'|'+(f['properties'].get('name_en') or '')
    if any(k in n for k in ('Shabelle','Shabeelle','Shebele','Jubba','Genale')):
        keep.append(f); print('river',n, f['geometry']['type'], len(str(f['geometry'])))
out2={'type':'FeatureCollection','features':[{'type':'Feature','properties':{'name':f['properties'].get('name_en') or f['properties'].get('name')},'geometry':{'type':f['geometry']['type'],'coordinates':rnd(f['geometry']['coordinates'])}} for f in keep]}
pp=json.load(open(NE+'ne_10m_populated_places.geojson'))
places=[f for f in pp['features'] if f['properties'].get('ADM0_A3') in ('SOM','SOL')]
print('places',[(f['properties']['NAME'],f['properties'].get('POP_MAX')) for f in places])
out3={'type':'FeatureCollection','features':[{'type':'Feature','properties':{'name':f['properties']['NAME'],'pop':f['properties'].get('POP_MAX')},'geometry':{'type':'Point','coordinates':rnd(f['geometry']['coordinates'])}} for f in places]}
c=json.load(open(NE+'ne_50m_admin_0_countries.geojson'))
nb=[f for f in c['features'] if f['properties'].get('ADM0_A3') in ('ETH','KEN','DJI','SOM','SOL')]
out4={'type':'FeatureCollection','features':[{'type':'Feature','properties':{'name':f['properties']['ADMIN']},'geometry':{'type':f['geometry']['type'],'coordinates':rnd(f['geometry']['coordinates'],2)}} for f in nb]}
json.dump({'adm1':out1,'rivers':out2,'places':out3,'countries':out4},open('data/geo_somalia.json','w'),separators=(',',':'))
import os; print('bytes',os.path.getsize('data/geo_somalia.json'))
