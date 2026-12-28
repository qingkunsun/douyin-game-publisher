"""Produce local review documents from the supplied project snapshot only."""
import re, os
from pathlib import Path
from itertools import islice
from collections import deque
from functools import lru_cache
from reportlab.pdfbase import pdfmetrics as fm
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from PIL import Image, ImageOps
from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.oxml.ns import qn
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

INK,TEAL,MUTED='#112F44','#067969','#526A7B'
W,H=A4
X=42
WIDTH=W-2*X
MISSING='【待补充】'

@lru_cache
def fonts():
    path=Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'
    for tag,file in [('CN','msyh.ttc'),('Strong','msyhbd.ttc')]:
        fm.registerFont(TTFont(tag,str(path/file)))

def wrap(text,width=WIDTH,size=11,font='CN'):
    for line in text.splitlines():
        if not line.strip():
            continue
        row=[]
        used=0
        for c in line.expandtabs(4):
            n=fm.stringWidth(c,font,size)
            if used+n>width:
                yield ''.join(row)
                row=[]
                used=0
            used+=n
            row.append(c)
        if row:
            yield ''.join(row)

def put(cv,x,y,s,size=11,color=INK,font='CN',limit=WIDTH):
    cv.setFont(font,min(size,size*limit/max(1,fm.stringWidth(s,font,size))))
    cv.setFillColor(color)
    cv.drawString(x,H-y,s)

def sheet(cv,title,kind,num):
    put(cv,X,40,title,11,INK,'Strong',WIDTH-115)
    put(cv,W-X-88,40,kind,10,TEAL,'Strong',88)
    cv.setFillColor(TEAL)
    cv.rect(X,H-54,WIDTH,1,fill=1,stroke=0)
    cv.rect(X,47,WIDTH,.6,fill=1,stroke=0)
    put(cv,X,H-29,kind,9,MUTED)
    put(cv,W-X-38,H-29,f'{num:03d}',10,INK,'Strong')

def source_pdf(title,dest,sources):
    cv=Canvas(str(dest),pagesize=A4)
    cv.setTitle(title+' 源程序')
    lines=(t for _,s in sources for t in wrap(s,size=8.5))
    pages=iter(lambda:list(islice(lines,50)),[])
    front=list(islice(pages,30))
    back=list(deque(pages,maxlen=30))
    # Preserve page boundaries, including a partial final page.
    selected=front+back
    if not selected:
        raise ValueError('没有可排版的源程序，请选择含有效源码的目录。')
    for k,rows in enumerate(selected,1):
        sheet(cv,title,'源程序',k)
        for j,line in enumerate(rows):
            put(cv,X,71+j*14.35,line,8.5)
        cv.showPage()
    cv.save()

def manual(title,dest,p,shots):
    cv=Canvas(str(dest),pagesize=A4)
    cv.setTitle(title+' 软件操作说明书')
    no=0
    y=0
    def page():
        nonlocal no,y
        if no:
            cv.showPage()
        no+=1
        sheet(cv,title,'软件操作说明书',no)
        y=87
    def block(tag,text):
        nonlocal y
        if y>724:
            page()
        put(cv,X,y,tag,14,TEAL,'Strong')
        y+=25
        for line in wrap(text):
            if y>775:
                page()
            put(cv,X,y,line,11)
            y+=20
        y+=13
    page()
    put(cv,X,y+6,'软件操作说明书',21,INK,'Strong')
    y+=46
    block('01    游戏简介',p['description'])
    block('02    操作流程',p['steps'])
    block('03    功能与技术特点',p['tech'])
    if not shots:
        block('04    游戏界面','【待补充】请提供实际运行截图，并按操作顺序命名。')
    for i,file in enumerate(shots,1):
        with Image.open(file) as im:
            pic=ImageOps.exif_transpose(im)
            w,h=pic.size
            scale=min(WIDTH/w,580/h)
            w,h=w*scale,h*scale
            if y+50+h>776:
                page()
            put(cv,X,y,'04    游戏界面     /     图 %02d'%i,13,TEAL,'Strong')
            y+=16
            cv.drawImage(ImageReader(pic),(W-w)/2,H-y-h,w,h,mask='auto')
            y+=h+19
            put(cv,X,y,Path(file).stem,9,MUTED)
            y+=33
    cv.save()

def draft(title,dest,sections):
    doc=Document()
    pg=doc.sections[0]
    pg.page_width=Cm(21)
    pg.page_height=Cm(29.7)
    pg.left_margin=pg.right_margin=Cm(2)
    pg.top_margin=pg.bottom_margin=Cm(2.1)
    def write(par,t,size=10,color=INK,bold=False):
        r=par.add_run(t)
        r.font.name='Microsoft YaHei'
        r._element.rPr.rFonts.set(qn('w:eastAsia'),'微软雅黑')
        r.font.color.rgb=RGBColor.from_string(color[1:])
        r.bold=bold
        r.font.size=Pt(size)
        par.paragraph_format.space_after=Pt(5)
        par.paragraph_format.space_before=Pt(3)
    write(pg.header.paragraphs[0],title,9,MUTED)
    write(pg.footer.paragraphs[0],'内部填报底稿   /   请在对应平台核实字段、签章及附件要求',9,MUTED)
    write(doc.add_paragraph(),'软件登记与作品备案',20,INK,True)
    write(doc.add_paragraph(),'据本次项目快照整理。待补内容须核实后再填入官方表单。',10,MUTED)
    for i,(name,items) in enumerate(sections,1):
        h=doc.add_paragraph()
        h.paragraph_format.keep_with_next=True
        write(h,f'0{i}    {name}',14,TEAL,True)
        t=doc.add_table(rows=0,cols=2)
        t.autofit=False
        t.columns[0].width=Cm(4)
        t.columns[1].width=Cm(13)
        t.style='Light Shading Accent 1'
        for key,val in items:
            c1,c2=t.add_row().cells
            write(c1.paragraphs[0],key,10,INK,True)
            write(c2.paragraphs[0],val,10,'#AA4D16' if MISSING in val else INK)
    doc.save(dest)

def checklist(dest,p):
    wb=Workbook()
    ws=wb.active
    ws.title='ICP 核准'
    ws.sheet_view.showGridLines=False
    ws.freeze_panes='B2'
    rows=[
      ['核对项','已知信息或办理提示','进度','备注'],
      ['入口','无版号游戏先核对作品备案申请是否已审核通过。'],
      ['游戏名称',p['name']],['AppID',p['appid']],
      ['主体资质','以账号认证主体为准，核对证件有效期及属地要求。'],
      ['主办者信息','核对证件地址、通讯地址与属地补充材料。'],
      ['负责人','个人主体由本人办理，备好本人手机号及应急联系方式。'],
      ['服务内容','按实际玩法核对服务类别、内容及前置审批要求。'],
      ['网络资源','核对平台预填信息及项目实际使用的域名、IP 等。'],
      ['身份核验','按官方页面完成核验，勿在此保存证件号或验证码。'],
      ['短信验证','收到验证短信后 24 小时内由负责人到工信部完成核验。'],
      ['核准结果','在开发者后台核对状态、编号，如退回请记录补正项。'],
      ['官方指引','https://developer.open-douyin.com/docs/resource/zh-CN/mini-game/guide/minigame/icp/icp-filings']]
    for col,n in zip('ABCD',(20,64,18,34)):
        ws.column_dimensions[col].width=n
    for i,row in enumerate(rows,1):
        ws.row_dimensions[i].height=48
        for j,val in enumerate(row if i==1 else row+['待核对',''],1):
            c=ws.cell(i,j)
            c.value=val
            c.data_type='s'
            c.alignment=Alignment(vertical='center',wrap_text=True,indent=1)
            c.font=Font(name='微软雅黑',size=10,bold=i==1 or j==1,color='FFFFFF' if i==1 else '16364A')
            c.fill=PatternFill('solid',fgColor='067969' if i==1 else ('EAF3F6' if i%2==0 else 'F8FAFB'))
    ws['B13'].hyperlink=rows[-1][1]
    ws.sheet_properties.pageSetUpPr.fitToPage=True
    ws.page_setup.orientation='landscape'
    ws.page_setup.fitToWidth=ws.page_setup.fitToHeight=1
    wb.save(dest)

def generate(p,out,sources,shots):
    fonts()
    out=Path(out)
    out.mkdir(parents=True,exist_ok=True)
    p={k:re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]','',str(p.get(k) or '')).strip() or MISSING
       for k in 'name version date owner engine tech steps description appid keywords'.split()}
    title=p['name']+'  '+p['version']
    sources=list(sources)
    n=sum(len(s.splitlines()) for _,s in sources)
    source_pdf(title,out/'源程序鉴别材料.pdf',sources)
    manual(title,out/'软件操作说明书.pdf',p,shots)
    sections=[
       ('软件著作权登记',[
        ('软件名称',p['name']),('版本号',p['version']),('著作权人',p['owner']),
        ('开发完成日期',p['date']),('开发方式及归属',MISSING+' 对照合作或委托合同核实。'),
        ('发表情况',MISSING+' 核实是否发表及首次发表信息。'),
        ('引擎或框架',p['engine']),('开发与运行环境',MISSING+' 补充软硬件配置、系统及语言。'),
        ('源程序量',f'所选 {len(sources)} 个文件，共 {n} 行（含空行，按原始文本统计）。核实自有代码范围。'),
        ('主要功能',p['description']),('技术特点',p['tech'])]),
       ('小游戏作品备案与上架',[
        ('游戏名称',p['name']),('AppID',p['appid']),('玩法与操作',p['steps']),
        ('关键词',p['keywords']),('运营主体',MISSING+' 若与权利人不同，请核实授权链。'),
        ('商业模式',MISSING+' 说明广告、道具、付费和奖励机制。'),
        ('内容与权利',MISSING+' 核对素材授权、用户内容及隐私处理。'),
        ('办理前核对','核对正式软著证书、主体信息及版本审核通过记录，再按后台要求填报。')])]
    draft(title,out/'软件登记与作品备案填报底稿.docx',sections)
    checklist(out/'ICP核准清单.xlsx',p)

