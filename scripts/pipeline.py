"""Offline checks of an explicitly chosen game project. No project code is executed."""
from pathlib import Path
import html
import json
import os
import re
import shutil
from datetime import datetime
from PIL import Image, ImageOps

EXT = set(".ts .tsx .js .jsx .mjs .cjs .cs .lua .gd .cpp .cc .c .h .hpp .html .htm .vue .shader .glsl".split())
SKIP = set(("node_modules bower_components .git dist build builds target logs library temp obj bin "
            "vendor vendors thirdparty third_party third-party external externals plugins packages "
            "sdk sdks native engine engine-src cocos2d cocos2d-x cocos-js unitypackage generated "
            "cache typings types test tests coverage __pycache__ 04-上架素材 05-抖音发布包 06-测试报告").split())
PRIV = re.compile(r'(?i)(?:^\.env|\.pem$|\.pfx$|\.p12$|\.key$|\.jks$|\.keystore$|\.git$|^id_rsa|^credentials?\.|^secrets?\.|^service.account|^project.private.config.json$|^\.npmrc$)')
SECRETS = re.compile(
    r"""(?ix)(?:-----BEGIN\s+(?:\w+\s+)*PRIVATE\s+KEY|AKIA[0-9A-Z]{16}\b|ghp_[a-z0-9]{30,}|
    \bsk-(?:proj-)?[a-z0-9_\-]{24,}|\bbearer\s+[a-z0-9_.\-]{15,}|
    (?:app[_-]?secret|secret[_-]?(?:key|id)|private[_-]?key|api[_-]?key|password|passwd|access[_-]?(?:token|key)|(?:refresh[_-]?)?token|client[_-]?secret|authorization)
    ["'`]?\s*[:=]\s*["'`][^"'\r\n`]{3,})""")
VENDOR = re.compile(r'(?i)(?:\.min\.|\.bundle\.|\.d\.ts$|\.generated\.|\.g\.cs$|(?:^|[-.])(?:jquery|three|pixi|phaser|axios|lodash|cocos2d|egret|weapp-adapter|laya|babylon|protobuf)(?:[-.]|$))')


def local(value, label, file=False):
    path = Path(str(value).strip().strip('"'))
    if not path.is_absolute() or str(path).startswith(('\\\\','//')):
        raise ValueError(label + '需要本机绝对路径')
    p = path.resolve()
    if p.parent == p or (not p.is_file() if file else not p.is_dir()):
        raise ValueError(label + '路径不可用，请选择具体文件或项目目录')
    if not file and p in (Path.home(), Path.home() / 'Documents', Path.home() / 'Desktop'):
        raise ValueError('请选择具体项目子目录')
    return p


def link(f):
    return f.is_symlink() or f.is_junction()


def scan(root, excluded, notes):
    entries, skipped, size = [], 0, 0
    def reject(name):
        nonlocal skipped
        skipped += 1
        if skipped <= 35:
            notes.append('排除  ·  ' + name)

    def visit_error(err):
        raise ValueError('源码目录不可读，请检查读取权限。') from err

    def omit(f):
        rel = f.relative_to(root).as_posix().lower()
        return rel in excluded or f.name.lower() in excluded or link(f) or f.name.startswith('.')

    for directory, folders, files in os.walk(root, onerror=visit_error):
        d = Path(directory)
        for name in folders[:]:
            f = d / name
            if name.lower() in SKIP or omit(f):
                folders.remove(name)
                reject(f.relative_to(root).as_posix() + '/')
        folders.sort(key=str.casefold)
        for name in sorted(files, key=str.casefold):
            f = d / name
            if f.suffix.lower() not in EXT:
                continue
            rel = f.relative_to(root).as_posix()
            if omit(f) or VENDOR.search(name) or PRIV.search(name):
                reject(rel)
                continue
            if f.stat().st_size > 2_000_000:
                reject(rel + '（文件过大）')
                continue
            try:
                code = f.read_text(encoding='utf-8-sig')
            except UnicodeDecodeError:
                reject(rel + '（非 UTF-8，请转换后重试）')
                continue
            if not code.strip() or '\0' in code or max(map(len, code.splitlines()),default=0) > 2000:
                reject(rel + '（空文件、二进制或疑似打包产物）')
                continue
            if SECRETS.search(code):
                notes.append('敏感字段命中，整份源码已排除  ·  ' + rel)
                continue
            size += len(code)
            if size > 24_000_000:
                raise ValueError('本次源码超过 2400 万字符，请缩小范围并排除生成文件。')
            entries.append((rel, code))
            if len(entries) > 6000:
                raise ValueError('源码文件超过 6000 个，请缩小项目范围或排除第三方目录。')
    if skipped > 35:
        notes.append(f'另排除 {skipped-35} 项。请核实源码清单。')
    if not entries:
        raise ValueError('未找到可用源码，请选择原始项目并检查 UTF-8 编码、排除规则和敏感字段。')
    return entries


def collect_media(p, art, notes):
    shots = []
    if p.get('shots'):
        folder = local(p['shots'], '截图目录')
        if folder == art:
            raise ValueError('请使用独立的截图输入目录')
        files = sorted((f for f in folder.iterdir() if f.suffix.lower() in {'.jpg','.jpeg','.png','.webp'}
                        and not link(f) and f.is_file()), key=lambda f:f.name.casefold())
        if len(files) > 50:
            raise ValueError('截图超过 50 张，请将需要的截图放在独立目录中。')
        for i, f in enumerate(files, 1):
            try:
                with Image.open(f) as im:
                    if im.width * im.height > 32_000_000:
                        raise ValueError('截图超过 3200 万像素，请缩小图片后重试')
                    path = art / f'游戏截图-{i:02}.png'
                    rgb = ImageOps.exif_transpose(im).convert('RGBA')
                    rgb.info.clear()
                    rgb.save(path)
                    shots.append(path)
            except (OSError, Image.DecompressionBombError):
                notes.append('截图无法读取  ·  ' + f.name)
    if not shots:
        notes.append('未提供有效游戏截图，请运行游戏后补充真实截图。')
    if p.get('icon'):
        with Image.open(local(p['icon'], '图标', True)) as im:
            if im.width * im.height > 32_000_000:
                raise ValueError('图标像素过大，请改用常规大小的图片。')
            icon = ImageOps.exif_transpose(im).convert('RGBA')
            icon.info.clear()
            icon.save(art / '游戏图标.png')
            if icon.width != icon.height:
                notes.append('图标非正方形，已保留原比例。请按后台规范调整。')
    else:
        notes.append('请补充拥有使用权的游戏图标。')
    for key, title in [('description','游戏简介'),('keywords','搜索关键词')]:
        if p.get(key,'').strip():
            (art / (title+'.txt')).write_text(p[key],encoding='utf-8-sig')
        else:
            notes.append('缺少' + title)
    return shots


def check_build(build, p, root, out, notes):
    if not build:
        notes.append('未检测到抖音发布包。请在引擎中构建，或指定含 game.js 的输出目录。')
        return '待构建'
    errors = []
    if out.is_relative_to(build) or build.is_relative_to(out):
        errors.append('输出与包目录重叠')
    if root == build:
        errors.append('项目根目录不可整体打包。请将发布包放到独立目录。')
    if not (build/'game.js').is_file() or not (build/'game.js').stat().st_size:
        errors.append('缺少非空入口 game.js')
    for file in ('game.json', 'project.config.json'):
        try:
            data = json.loads((build/file).read_text(encoding='utf-8-sig'))
            if not isinstance(data,dict):
                raise ValueError()
        except (OSError, ValueError):
            errors.append(file + ' 缺失或格式错误')
            continue
        if file == 'project.config.json':
            app = data.get('appid') or data.get('appId')
            if not app:
                notes.append('工程配置没有 AppID，导入开发者工具时请核对。')
            elif p.get('appid') and app != p['appid']:
                errors.append('AppID 与工程配置不一致')
            if data.get('compileType') in ('miniprogram', 'miniProgram'):
                errors.append('工程类型为小程序，请确认导出目标。')
    if not errors:
        def failed(e):
            raise ValueError('发布包包含无法访问的路径') from e
        for directory, folders, files in os.walk(build,onerror=failed):
            for name in folders + files:
                f = Path(directory)/name
                if link(f) or PRIV.search(name) or name.lower() in {'.svn','.hg','node_modules'}:
                    errors.append('包含链接、私密文件或非发布目录  ·  ' + f.relative_to(build).as_posix())
                elif f.suffix.lower() in {'.js','.json','.ts','.txt','.html','.xml','.yaml','.mjs'} and f.is_file():
                    with f.open('r',encoding='utf-8',errors='replace') as stream:
                        tail = ''
                        while block := stream.read(262144):
                            if SECRETS.search(tail + block):
                                errors.append('包含疑似敏感字段  ·  ' + f.relative_to(build).as_posix())
                                break
                            tail = block[-256:]
            if errors:
                break
    if errors:
        notes.extend('未复制发布包  ·  ' + e for e in errors)
        return '需核查'
    shutil.copytree(build, out/'05-抖音发布包'/'bytedance-mini-game')
    return '已复制'


def report(p, out, sources, shots, state, notes):
    folder = out/'06-测试报告'
    folder.mkdir(exist_ok=True)
    esc = lambda v: html.escape(str(v))
    n = sum(len(code.splitlines()) for _,code in sources)
    items = ''.join('<li>'+esc(s)+'</li>' for s in notes)
    rows = ''.join(f'<tr><td>{esc(name)}</td><td>{len(code.splitlines()):,}</td></tr>' for name,code in sources)
    stats = ''.join(f'<section>{label}<b>{v}</b></section>' for label,v in [
        ('源码文件',len(sources)), ('总行数',f'{n:,}'), ('游戏截图',len(shots)), ('发布包',state)])
    css = """body{margin:auto;padding:5vw 4vw;max-width:980px;background:#f4f7fb;color:#122945;
    font:15px/1.65 "Microsoft YaHei",sans-serif;overflow-wrap:anywhere}header{background:#142f48;color:white;
    border-radius:20px;padding:30px}em{font:600 13px Arial;letter-spacing:2px;color:#84dfcb}
    h1{font-size:29px;margin:14px 0 6px}h2{font-size:19px}main{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:14px;margin-top:18px}
    section,article{padding:22px;background:white;border-radius:14px;border:1px solid #dce7ef}b{display:block;font-size:24px;color:#0b746b}
    article{margin-top:18px}h2{margin:0}ul{padding-left:20px}summary{cursor:pointer;font-size:18px;font-weight:bold}
    table{margin-top:16px;border-collapse:collapse;width:100%;font-size:14px}td,th{text-align:left;padding:8px;border-bottom:1px solid #e0e8ef}
    tr td:last-child,tr th:last-child{text-align:right}p{color:#495e73}a{color:#006b6c}li{margin:6px 0}
    @media print{header,em{color:black}article,section{border:none;padding:0}}"""
    page = f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
    <title>项目检查 · {esc(p['name'])}</title><style>{css}</style><body>
    <header><em>RELEASE CHECK &nbsp; / &nbsp; {datetime.now():%Y.%m.%d %H:%M}</em>
    <h1>{esc(p['name'])} · {esc(p['version'])}</h1>{esc(p['engine'])}　/　项目静态检查</header>
    <main>{stats}</main><article><h2>核对记录 · {len(notes)}</h2>
    <p>以下包含自动排除的目录、资料缺项及异常记录。请核对源码清单，特别是第三方授权和敏感数据。</p>
    <ul>{items}</ul></article><article><h2>发布前人工验收</h2>
    <ol><li>核对软件名称、版本、权属、授权范围与截图，检查源码是否包含密钥、账号或个人信息。</li>
    <li>使用抖音开发者工具导入发布包，验证启动、存档、切后台、弱网、屏幕适配及真机性能。</li>
    <li>逐项核查隐私声明、权限、客服与广告场景，测试广告取消和播放失败时的奖励逻辑。</li>
    <li>对照<a href="https://developer.open-douyin.com/docs/resource/zh-CN/mini-game/guide/minigame/examineguide">官方版本提审指引</a>核实提审要求。</li></ol>
    <p>本报告仅检查本地文件，未运行游戏、上传发布包或验证平台状态。敏感信息检测仅覆盖部分常见模式。</p></article>
    <article><details open><summary>纳入源码清单</summary><table><tr><th>项目相对路径</th><th>原始行数</th></tr>{rows}</table></details></article>
    </body></html>"""
    (folder/'项目检查.html').write_text(page,encoding='utf-8')
    return f'{len(sources)} 份源码 · {n} 行 · {len(shots)} 张截图 · 发布包{state} · {len(notes)} 条核对记录'


def run(p, out):
    root = local(p['root'], '游戏项目')
    out = Path(out).resolve()
    if root.is_relative_to(out):
        raise ValueError('请选择独立于材料输出目录的游戏项目。')
    if not p.get('engine') or p['engine'] == '自动识别':
        if (root/'ProjectSettings/ProjectVersion.txt').is_file():
            p['engine'] = 'Unity'
        elif (root/'project.godot').is_file():
            p['engine'] = 'Godot'
        elif (root/'assets').is_dir() and ((root/'settings').is_dir() or (root/'project.json').is_file() or
             ((root/'package.json').is_file() and '"creator"' in (root/'package.json').read_text('utf-8',errors='ignore'))):
            p['engine'] = 'Cocos Creator'
        elif (root/'game.js').is_file() and (root/'game.json').is_file():
            p['engine'] = '原生'
        elif (root/'index.html').is_file():
            p['engine'] = 'H5'
        else:
            p['engine'] = '未识别'
    build = local(p['build'],'发布包') if p.get('build') else next(
        (f for f in [root/'build/bytedance-mini-game',root/'build/douyin',root]
         if not link(f) and (f/'game.js').is_file() and (f/'game.json').is_file() and f.resolve().is_relative_to(root)),None)
    exclude = {s.strip().replace('\\','/').strip('/').lower() for s in re.split('[,，\n]',p.get('exclude','')) if s.strip()}
    for f in (out,build):
        if f and f != root and f.is_relative_to(root):
            exclude.add(f.relative_to(root).as_posix().lower())
    notes = []
    sources = scan(root,exclude,notes)
    art = out/'04-上架素材'
    art.mkdir(exist_ok=True)
    shots = collect_media(p,art,notes)
    state = check_build(build,p,root,out,notes)
    return sources, shots, report(p,out,sources,shots,state,notes)
