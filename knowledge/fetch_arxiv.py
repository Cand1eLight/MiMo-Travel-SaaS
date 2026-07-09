import urllib.request, ssl, xml.etree.ElementTree as ET
id='2404.19245'
url=f'https://export.arxiv.org/api/query?id_list={id}'
ctx=ssl.create_default_context()
req=urllib.request.Request(url, headers={'User-Agent':'Mozilla/5.0'})
with urllib.request.urlopen(req, context=ctx) as r:
    data=r.read().decode('utf-8')
print('status:ok')
print('len:'+str(len(data)))
print(data[:2000])
