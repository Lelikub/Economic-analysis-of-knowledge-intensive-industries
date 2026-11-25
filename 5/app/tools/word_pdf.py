"""Изолированная конвертация скрытым Word; исходный DOCX открыт только для чтения."""
import json
from pathlib import Path
import sys

if hasattr(sys.stdout,'reconfigure'): sys.stdout.reconfigure(encoding='utf-8')
if hasattr(sys.stderr,'reconfigure'): sys.stderr.reconfigure(encoding='utf-8')

def render(path):
    import win32com.client
    from pypdf import PdfReader
    word=None; doc=None
    try:
        word=win32com.client.DispatchEx('Word.Application'); word.Visible=False; word.DisplayAlerts=0; word.AutomationSecurity=3
        doc=word.Documents.Open(str(path),ReadOnly=True,AddToRecentFiles=False,Visible=False)
        doc.Repaginate(); pdf=path.with_suffix('.pdf'); doc.ExportAsFixedFormat(str(pdf),17)
        pages=int(doc.ComputeStatistics(2))
        captions=[{'text':p.Range.Text.strip(),'page':int(p.Range.Information(3))} for p in doc.Paragraphs if p.Range.Text.strip().startswith('Рисунок ')]
        images=[{'page':int(s.Range.Information(3)),'width_points':float(s.Width),'height_points':float(s.Height)} for s in doc.InlineShapes]
    finally:
        if doc is not None: doc.Close(False)
        if word is not None: word.Quit()
    reader=PdfReader(pdf); texts=[p.extract_text() or '' for p in reader.pages]
    same=len(captions)==len(images)==5 and all(c['page']==s['page'] for c,s in zip(captions,images))
    return {'status':'PASS' if pages==7 and len(reader.pages)==7 and all(t.strip() for t in texts) and same else 'FAIL',
        'engine':'Microsoft Word COM','page_count':pages,'pdf_pages':len(reader.pages),'captions':captions,'images':images,
        'caption_image_same_page':same,'nonempty_pages':all(t.strip() for t in texts),'pdf':str(pdf),'visual_status':'NOT_VERIFIED'}

if __name__=='__main__': print(json.dumps(render(Path(sys.argv[1]).resolve()),ensure_ascii=False))
