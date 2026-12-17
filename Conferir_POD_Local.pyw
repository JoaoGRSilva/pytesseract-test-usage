"""Conferência local de POD. Coloque este arquivo junto de config.py."""
import sys, os, subprocess, json, hashlib, re, getpass
from pathlib import Path
from datetime import datetime, date
from io import BytesIO
ROOT = Path(__file__).resolve().parent
if __name__ == "__main__" and os.name == "nt":
    exe = ROOT / ".venv/Scripts/pythonw.exe"
    if exe.is_file() and Path(sys.prefix).resolve() != (ROOT / ".venv").resolve():
        subprocess.Popen([str(exe), str(Path(__file__).resolve()), *sys.argv[1:]], cwd=ROOT)
        sys.exit()
import tkinter as tk
from tkinter import ttk, messagebox as mb, filedialog
try:
    import config
    import pymupdf as fitz
    from PIL import Image, ImageTk, ImageOps
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from services.excel_writer import ExcelWriter
except Exception as e:
    if __name__ == "__main__":
        mb.showerror("Conferência POD", f"Coloque o arquivo ao lado de config.py e confira a .venv.\n{e}")
    raise

tipos = ["Sem ocorrência", "FALTA_PRODUTO", "AVARIA", "PRODUTO_DIVERGENTE",
         "QUANTIDADE_DIVERGENTE", "RECUSA_ENTREGA", "ENTREGA_PARCIAL", "OUTROS"]
campos = ["numero_nf","serie","numero_frete","data_entrega","recebedor","tipo_ocorrencia","ocorrencia_descricao"]
rotulos = ["Nota fiscal","Série","Frete","Entrega (dd/mm/aaaa)","Recebedor","Ocorrência","Detalhes da ocorrência"]
navy, teal, muted, bg = "#142E48","#006D64","#546A7C","#EFF3F6"

def digest(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()

def data(s):
    s = str(s or "").strip()
    if re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}",s):
        return datetime.strptime(s,"%d/%m/%Y").date()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}",s):
        return date.fromisoformat(s)
    raise ValueError("Informe a data da entrega com ano completo.")

def validar(d, recebido):
    d = {k:str(d.get(k) or "").strip() for k in campos}
    for k,n,t in [("numero_nf",9,"A NF"),("numero_frete",10,"O frete")]:
        if not re.fullmatch(f"[0-9]{{{n}}}",d[k]) or not d[k].strip("0"):
            raise ValueError(f"{t} precisa de {n} dígitos. Se estiver ilegível, pule o item.")
    if d["serie"] and not re.fullmatch("[0-9]{1,3}",d["serie"]):
        raise ValueError("Confira a série.")
    dt=data(d["data_entrega"])
    if dt > date.today() or (recebido and dt > date.fromisoformat(recebido[:10])):
        raise ValueError("Entrega posterior a hoje ou ao recebimento do e-mail.")
    d["data_entrega"]=dt.isoformat()
    if d["tipo_ocorrencia"] not in tipos:
        raise ValueError("Selecione se houve ocorrência.")
    if (d["tipo_ocorrencia"] != tipos[0]) != bool(d["ocorrencia_descricao"]):
        raise ValueError("Preencha os detalhes somente quando houver ocorrência.")
    return d

from openpyxl import load_workbook
from openpyxl.worksheet.table import Table, TableStyleInfo
from services.document_reader import DocumentReader
from services.proof_extractor import extrair_do_resultado_documento
from services.metadata_reader import carregar_metadados
from tempfile import TemporaryDirectory, NamedTemporaryFile
from concurrent.futures import ThreadPoolExecutor
from tkinter.simpledialog import askstring
import shutil

BASE = Path(config.POD_LOCAL_DIR) / "PlanoB"

def fila(pasta, progresso, leitor=None):
    itens, erros, vistos = [], [], set()
    arquivos = sorted(p for p in pasta.iterdir() if p.is_file() and
                      p.suffix.lower() in {".jpg",".jpeg",".png",".pdf"})
    with TemporaryDirectory() as tmp:
        leitor = leitor or DocumentReader(ocr_enabled=True,render_dir=tmp,ocr_text_dir=tmp)
        for n,p in enumerate(arquivos,1):
            progresso(f"OCR {n}/{len(arquivos)}   •   {p.name}")
            try:
                sha=digest(p)
                if sha in vistos:
                    erros.append(f"{p.name} • conteúdo repetido no lote, exibido uma vez")
                    continue
                recebido=""
                if p.with_suffix(".json").is_file():
                    try:
                        meta=carregar_metadados(p.with_suffix(".json"),arquivo_esperado=p.name)
                        recebido=meta["data_recebimento_dt"].isoformat()
                    except Exception as e:
                        erros.append(f"{p.name} • informe o recebimento manualmente ({e})")
                try:
                    leitura=leitor.read(p)
                    d=extrair_do_resultado_documento(leitura)
                except Exception as e:
                    erros.append(f"{p.name} • confira manualmente ({e})")
                    paginas=1
                    if p.suffix.lower()==".pdf":
                        with fitz.open(p) as pdf: paginas=len(pdf)
                    d={"comprovantes":[],"pendencias":[dict(pagina=i+1,motivo="Falha de leitura") for i in range(paginas)]}
                candidatos=(d.get("recuperacao_nf") or {}).get("nfs_candidatas",[])
                grupo=[]
                for tipo,lista in [("NF",d["comprovantes"]),("Verificar",d.get("pendencias",[]))]:
                    for i,c in enumerate(lista):
                        if c.get("motivo")=="documento_de_transporte" and d["comprovantes"]:continue
                        grupo.append((tipo,i,c))
                for tipo,i,c in grupo or [("Verificar",0,{})]:
                    pag=int(c.get("pagina") or 1)
                    chave=f"{sha}/{tipo}/{i}/{pag}/{c.get('segmento')}/{c.get('numero_nf')}"
                    itens.append(dict(id=chave,caminho=p,sha=sha,pagina=pag,orig=c,
                                      recebido=recebido,candidatos=candidatos,tipo=tipo))
                vistos.add(sha)
            except Exception as e:
                erros.append(f"{p.name} • {e}")
    return itens,erros

def destino(root, item, d):
    dia=date.fromisoformat(item["recebido"][:10])
    nome=f"Frete {d['numero_frete']} NF {d['numero_nf']}{item['caminho'].suffix.upper()}"
    return root / dia.strftime("%Y/%m/%d") / nome

def copiar(item, alvo):
    origem=item["caminho"]
    if digest(origem)!=item["sha"]: raise ValueError("Original alterado. Atualize a fila.")
    alvo.parent.mkdir(parents=True,exist_ok=True)
    try: saida=alvo.open("xb")
    except FileExistsError:
        if digest(alvo)!=item["sha"]: raise ValueError(f"Outro comprovante já usa este nome. Confira os dados.\n{alvo}")
        return
    try:
        with saida, origem.open("rb") as entrada:
            shutil.copyfileobj(entrada,saida)
        if digest(alvo)!=item["sha"]:raise IOError("Cópia incompleta.")
    except Exception:
        alvo.unlink(missing_ok=True)
        raise

class Historico:
    def __init__(self,base):
        self.base=base
        base.mkdir(parents=True,exist_ok=True)
        self.p=base/"Controle_POD_Local.xlsx"
        self.root=base/"Canhotos"
        self.salvos,self.pend={},{}
        self.versao=None
        if self.p.exists():
            self.versao=digest(self.p)
            wb=load_workbook(self.p)
            for chave,status,registro in wb["_controle"].values:
                (self.salvos if status=="ok" else self.pend)[chave]=json.loads(registro)
            wb.close()

    def abertas(self):return self.pend
    def todos(self):return self.salvos
    def separar(self,item,valores,motivo):
        if not motivo.strip():raise ValueError("Informe o motivo.")
        self.gravar(item,valores,motivo.strip())

    def salvar(self,item,valores):
        if not item["recebido"]:raise ValueError("Informe a data de recebimento.")
        if date.fromisoformat(item["recebido"][:10])>date.today():raise ValueError("Recebimento futuro.")
        d=validar(valores,item["recebido"])
        self.gravar(item,d,"")

    def gravar(self,item,d,motivo):
        chave=item["id"]
        if chave in self.salvos:raise ValueError("Item já conferido.")
        if (digest(self.p) if self.p.exists() else None)!=self.versao:
            raise ValueError("Controle alterado fora da tela. Feche e reabra o aplicativo.")
        if self.p.with_name("~$"+self.p.name).exists():
            raise ValueError("Feche o Excel local antes de continuar.")
        if self.p.exists():
            wb=load_workbook(self.p)
        else:
            wb=Workbook()
            ws=wb.active
            ws.title="Sheet1"
            ws.append(list(ExcelWriter.COLUNAS))
            ws.freeze_panes="A2"
            for col,w in zip("ABCDEFGHIJKLMN",[22,17,10,18,20,28,22,22,32,25,28,38,24,58]):
                ws.column_dimensions[col].width=w
            wb.create_sheet("_controle").sheet_state="hidden"
        ws=wb["Sheet1"]
        if tuple(c.value for c in ws[1])!=tuple(ExcelWriter.COLUNAS):
            raise ValueError("O cabeçalho do controle local foi alterado.")
        log=wb["_controle"]
        reg=dict(d,arquivo=item["caminho"].name,caminho=str(item["caminho"]),sha256=item["sha"],
                 recebido=item["recebido"],pagina=item["pagina"],operador=getpass.getuser(),
                 candidatos=item["candidatos"],conferido_em=datetime.now().isoformat(timespec="seconds"),
                 motivo=motivo,segmento=item["orig"].get("segmento"))
        if not motivo:
            if any(v["numero_nf"]==d["numero_nf"] and v["serie"]==d["serie"] for v in self.salvos.values()):
                raise ValueError("NF e série já conferidas. Veja o Histórico.")
            alvo=destino(self.root,item,d)
            reg["destino"]=str(alvo)
            oc=d["tipo_ocorrencia"]!=tipos[0]
            recebido=datetime.fromisoformat(item["recebido"]).replace(tzinfo=None)
            ws.append([recebido,d["numero_nf"],d["serie"],d["numero_frete"],data(d["data_entrega"]),
                       d["recebedor"],item["orig"].get("qualidade_leitura") or None,"Conferida",
                       item["orig"].get("motivo"),"Sim" if oc else "Não",d["tipo_ocorrencia"] if oc else None,
                       d["ocorrencia_descricao"],"Pendente",alvo.relative_to(self.root).as_posix()])
            n=ws.max_row
            for c in ws[n]:
                if isinstance(c.value,str):c.data_type="s"
            ws.cell(n,1).number_format="dd/mm/yyyy hh:mm"
            ws.cell(n,5).number_format="dd/mm/yyyy"
            for j in (2,3,4):ws.cell(n,j).number_format="@"
            ref=f"A1:N{n}"
            if "tb_canhotos" not in ws.tables:
                tab=Table(displayName="tb_canhotos",ref=ref)
                tab.tableStyleInfo=TableStyleInfo(name="TableStyleMedium2",showRowStripes=True)
                ws.add_table(tab)
            else:
                tab=ws.tables["tb_canhotos"]
                tab.ref=ref
                if tab.autoFilter:tab.autoFilter.ref=ref
        if chave in self.pend:
            for c in log["A"]:
                if c.value==chave:log.delete_rows(c.row);break
        texto=json.dumps(reg,ensure_ascii=False)
        if len(texto)>32000:raise ValueError("Reduza o tamanho dos detalhes.")
        log.append([chave,"pendente" if motivo else "ok",texto])
        with NamedTemporaryFile(delete=False,dir=self.base,suffix=".xlsx") as f:tmp=Path(f.name)
        try:
            wb.save(tmp)
            versao=digest(tmp)
            if not motivo:copiar(item,alvo)
            os.replace(tmp,self.p)
            self.versao=versao
        except PermissionError as e:
            raise ValueError("Feche o Excel e confira a permissão da pasta. Tente novamente. Uma cópia idêntica será reaproveitada.") from e
        finally:
            wb.close()
            tmp.unlink(missing_ok=True)
        self.pend.pop(chave,None)
        (self.pend if motivo else self.salvos)[chave]=reg

def abrir(item):
    p=item["caminho"]
    if digest(p)!=item["sha"]:
        raise ValueError("Documento diferente do original. Reprocesse antes de conferir.")
    if p.suffix.lower()==".pdf":
        with fitz.open(p) as pdf:
            pg=pdf[item["pagina"]-1]
            escala=min(3,3000/max(pg.rect.width,pg.rect.height))
            pix=pg.get_pixmap(matrix=fitz.Matrix(escala,escala),alpha=False,colorspace=fitz.csRGB)
            return Image.frombytes("RGB",(pix.width,pix.height),pix.samples)
    with Image.open(p) as im:
        im=ImageOps.exif_transpose(im)
        im.thumbnail((3600,3600))
        return im.convert("RGB")

class Tela:
    def __init__(self,r):
        self.r=r
        r.report_callback_exception=lambda tipo,erro,tb:mb.showerror("Conferência POD",str(erro))
        r.title("POD   •   Conferência de entregas")
        r.geometry(f"{min(1220,r.winfo_screenwidth()-35)}x{min(735,r.winfo_screenheight()-90)}")
        r.minsize(980,640)
        if os.name=="nt": r.state("zoomed")
        r.configure(bg=bg)
        r.option_add("*Font", "{Segoe UI} 10")
        style=ttk.Style()
        style.theme_use("clam")
        style.configure("TCombobox",padding=4,fieldbackground="white")
        style.configure("TEntry",padding=5,fieldbackground="white")
        self.item=self.im=self.hist=None
        self.hist=Historico(BASE)
        self.itens=[]
        self.pasta=None
        self.f="A conferir"
        self.ocupado=False
        self.executor=ThreadPoolExecutor(max_workers=1)
        self.prefs=BASE/"pastas.json"
        if self.prefs.exists():
            pastas=json.loads(self.prefs.read_text(encoding="utf8"))
            self.pasta=Path(pastas["entrada"]) if pastas.get("entrada") else None
            self.hist.root=Path(pastas["destino"])
        self.filtro=tk.StringVar(value="A conferir")
        self.info=tk.StringVar()
        self.msg=tk.StringVar()
        self.base=None
        self.timer=None
        def label(p,t,size=10,cor=navy,bold=False,**kw):
            a=tk.Label(p,text=t,bg=p["bg"],fg=cor,anchor="w",font=("Segoe UI",size,"bold" if bold else "normal"),**kw)
            return a
        def botao(p,t,cmd,cor=navy):
            return tk.Button(p,text=t,command=cmd,bg=cor,fg="white",activebackground=teal,
                             activeforeground="white",relief="flat",cursor="hand2",padx=10,pady=5)
        def combo(p,v,op,tam):
            a=ttk.Combobox(p,values=op,textvariable=v,state="readonly",width=tam)
            a.bind("<<ComboboxSelected>>",lambda e:self.recarregar())
            return a
        top=tk.Frame(r,bg=navy,padx=16,pady=10)
        top.pack(fill="x")
        label(top,"POD   /   Conferência",15,"white",True).pack(side="left")
        botao(top,"Abrir Excel",self.exportar,teal).pack(side="right")
        botao(top,"Pasta de destino",self.destino).pack(side="right")
        botao(top,"Ler pasta",self.ler,teal).pack(side="right",padx=6)
        botao(top,"Selecionar entrada",self.entrada).pack(side="right")
        bar=tk.Frame(r,bg=bg,padx=15,pady=7)
        bar.pack(fill="x")
        combo(bar,self.filtro,["A conferir","Pendências salvas","Histórico"],19).pack(side="left")
        label(bar,"",11,teal,True,textvariable=self.info).pack(side="left",padx=14)
        label(bar,"Excel local  •  Sem lançamento online",9,muted).pack(side="right")
        label(r,"",10,navy,textvariable=self.msg,padx=14,pady=5).pack(side="bottom",fill="x")
        body=tk.Frame(r,bg=bg)
        body.pack(fill="both",expand=True,padx=12)
        body.grid_rowconfigure(0,weight=1)
        body.grid_columnconfigure(1,weight=1)
        q=tk.Frame(body,bg="white",padx=7,pady=9)
        q.grid(row=0,column=0,sticky="nsew")
        label(q,"Documentos",11,navy,True).pack(fill="x",pady=4)
        sb=ttk.Scrollbar(q)
        sb.pack(side="right",fill="y")
        self.lista=tk.Listbox(q,width=22,relief="flat",highlightthickness=0,exportselection=False,
            activestyle="none",fg=navy,selectbackground=teal,yscrollcommand=sb.set,font=("Segoe UI",10))
        self.lista.pack(expand=True,fill="both")
        sb.config(command=self.lista.yview)
        self.lista.bind("<<ListboxSelect>>",self.escolher)
        mid=tk.Frame(body,bg="#DDE5EB")
        mid.grid(row=0,column=1,sticky="nsew",padx=9)
        self.nome=label(mid,"",10,navy,True,padx=8,pady=8)
        self.nome.pack(fill="x")
        self.nome.bind("<Configure>",lambda e:self.nome.config(wraplength=max(100,e.width-20)))
        tools=tk.Frame(mid,bg="#DDE5EB",pady=6)
        tools.pack(side="bottom")
        for t,f in [("−",lambda:self.zoom(.8)),("+",lambda:self.zoom(1.25)),("Ajustar",lambda:self.zoom(0)),("Girar",self.girar)]:
            botao(tools,t,f).pack(side="left",padx=2)
        self.cv=tk.Canvas(mid,bg="#DDE5EB",highlightthickness=0,width=200,height=200)
        self.cv.pack(fill="both",expand=True)
        self.cv.bind("<ButtonPress-1>",lambda e:self.cv.scan_mark(e.x,e.y))
        self.cv.bind("<B1-Motion>",lambda e:self.cv.scan_dragto(e.x,e.y,gain=1))
        self.cv.bind("<MouseWheel>",lambda e:self.zoom(1.25 if e.delta>0 else .8))
        self.cv.bind("<Configure>",self.redesenhar)
        form=tk.Frame(body,bg="white",padx=13,pady=8)
        form.grid(row=0,column=2,sticky="nsew")
        form.columnconfigure(0,weight=1)
        form.columnconfigure(1,weight=1)
        label(form,"Dados da entrega",12,navy,True).grid(row=0,column=0,columnspan=2,sticky="w")
        self.dica=label(form,"",9,teal,wraplength=295,justify="left")
        self.dica.grid(row=1,column=0,columnspan=2,sticky="ew",pady=5)
        self.vars={}
        self.inputs={}
        for i,(k,t) in enumerate(zip(campos,rotulos)):
            y,x=divmod(i,2) if i<4 else (i-2,0)
            pos=dict(column=x,columnspan=1 if i<4 else 2,sticky="ew",padx=3)
            label(form,t,9,muted).grid(row=2+y*2,**pos,pady=(5,1))
            v=self.vars[k]=tk.StringVar()
            if i in (0,5):
                a=ttk.Combobox(form,textvariable=v,width=16,values=tipos if i==5 else [])
            else: a=ttk.Entry(form,textvariable=v,width=16)
            self.inputs[k]=a
            a.grid(row=3+y*2,**pos)
        self.ok=botao(form,"Confirmar e próximo   •   Ctrl+Enter",self.salvar,teal)
        self.ok.grid(row=13,column=0,columnspan=2,sticky="ew",pady=(12,5))
        self.extra=botao(form,"Adicionar NF",self.adicionar)
        self.extra.grid(row=14,column=0,sticky="ew",padx=2)
        botao(form,"Pular",self.pular).grid(row=14,column=1,sticky="ew",padx=2)
        self.separar_btn=botao(form,"Registrar pendência",self.separar,"#92400E")
        self.separar_btn.grid(row=15,column=0,columnspan=2,sticky="ew",pady=(6,0))
        self.auto=tk.StringVar()
        label(form,"",9,muted,textvariable=self.auto,wraplength=290,justify="left").grid(row=16,column=0,columnspan=2,sticky="w",pady=6)
        r.bind("<Control-Return>",lambda e:self.salvar())
        r.protocol("WM_DELETE_WINDOW",self.fechar)
        self.recarregar()

    def confirmar_saida(self):
        return self.base is None or self.valores()==self.base or mb.askyesno("Edição","Descartar os dados ainda não salvos?")

    def valores(self): return {k:v.get() for k,v in self.vars.items()}

    def fechar(self):
        if self.confirmar_saida():
            if self.ocupado:
                mb.showinfo("Leitura","Aguarde o fim da leitura.")
                return
            self.executor.shutdown(wait=False)
            self.r.destroy()

    def configurar(self,saida):
        if self.ocupado or (not saida and not self.confirmar_saida()):return
        atual=self.hist.root if saida else self.pasta or Path(config.POD_RECEBIDOS_DIR)
        p=filedialog.askdirectory(title="Destino dos canhotos" if saida else "Origem dos documentos",
                                  initialdir=str(atual if atual.is_dir() else ROOT),mustexist=True)
        if not p:return
        entrada=self.pasta if saida else Path(p)
        root=Path(p) if saida else self.hist.root
        if entrada and (entrada==root or root in entrada.parents):
            mb.showwarning("Pastas","Escolha uma entrada fora da pasta de destino.")
            return
        self.prefs.write_text(json.dumps(dict(entrada=str(entrada) if entrada else "",destino=str(root))),encoding="utf8")
        self.pasta,self.hist.root=entrada,root
        if not saida:
            self.itens=[]
            self.base=None
            self.ler()
        else:self.msg.set("Cópias futuras em "+str(root))

    def entrada(self):self.configurar(False)
    def destino(self):self.configurar(True)

    def ler(self):
        if self.ocupado:return
        if not self.pasta:return self.entrada()
        if not self.confirmar_saida():return
        self.base=None
        self.f="A conferir"
        self.filtro.set(self.f)
        self.itens=[]
        self.atualizar()
        self.ocupado=True
        self.progresso="Iniciando leitura..."
        tarefa=self.executor.submit(fila,self.pasta,lambda msg:setattr(self,"progresso",msg))
        def verificar():
            if not tarefa.done():
                self.msg.set(self.progresso)
                self.r.after(150,verificar)
                return
            self.ocupado=False
            try:self.itens,erros=tarefa.result()
            except Exception as e:
                self.msg.set("Confira a pasta de entrada.")
                mb.showerror("Leitura",str(e))
                return
            self.atualizar()
            self.msg.set(f"Entrada {self.pasta.name}   •   Cópias em {self.hist.root}")
            if erros:mb.showwarning("Avisos de leitura","\n".join(erros[:10]))
        verificar()

    def recarregar(self):
        if self.ocupado or not self.confirmar_saida():
            self.filtro.set(self.f)
            return
        self.f=self.filtro.get()
        self.atualizar()
        self.msg.set(f"Entrada {self.pasta or 'a selecionar'}   •   Cópias em {self.hist.root}")

    def atualizar(self,idx=0):
        salvos=self.hist.todos()
        abertas=self.hist.abertas()
        pend=[i for i in self.itens if i["id"] not in salvos and i["id"] not in abertas]
        self.info.set(f"{len(pend)} na fila     •     {len(salvos)} conferidos     •     {len(abertas)} pendentes")
        self.lista.delete(0,"end")
        self.fila=pend
        if self.f in ("Histórico","Pendências salvas"):
            if self.f=="Pendências salvas": salvos=abertas
            self.fila=[]
            for chave,d in reversed(list(salvos.items())):
                caminho=Path(d["caminho"])
                if not caminho.is_file() and d.get("destino"):caminho=Path(d["destino"])
                self.fila.append(dict(id=chave,caminho=caminho,sha=d["sha256"],
                    pagina=d["pagina"],orig=d,recebido=d["recebido"],candidatos=d.get("candidatos",[]),tipo=self.f))
        for i in self.fila:
            nf=i["orig"].get("numero_nf")
            self.lista.insert("end",f"{nf or i['caminho'].stem[:14]}  ·  p. {i['pagina']}  ·  {i['orig'].get('segmento','')}")
        self.mostrar(min(idx,len(self.fila)-1))

    def escolher(self,e):
        if not self.lista.curselection():return
        i=self.lista.curselection()[0]
        if self.confirmar_saida(): self.mostrar(i)
        else:
            self.lista.selection_clear(0,"end")
            self.lista.selection_set(self.idx)

    def mostrar(self,idx):
        self.idx=idx
        self.base=self.item=self.im=None
        self.cv.delete("all")
        self.auto.set("")
        self.dica.config(text="")
        self.separar_btn.config(state="disabled")
        self.ok.config(state="disabled")
        self.extra.config(state="disabled")
        for k,v in self.vars.items():
            v.set("")
            self.inputs[k].config(state="disabled")
        if idx<0:
            self.nome.config(text="Nenhum item nesta lista")
            self.msg.set("Selecione a entrada ou clique em Ler pasta.")
            return
        self.lista.selection_clear(0,"end")
        self.lista.selection_set(idx)
        self.lista.see(idx)
        item=self.item=self.fila[idx]
        d=item["orig"]
        self.nome.config(text=f"{item['caminho'].name}   •   Página {item['pagina']}")
        self.inputs["numero_nf"].config(values=item["candidatos"])
        dica=d.get("motivo") or ("Data " + str(d.get("data_entrega_status","a conferir")))
        if item["candidatos"]: dica="Sugestões do documento no campo NF. Confira a região antes de selecionar."
        if self.f=="Pendências salvas": dica=d["motivo"]
        if self.f=="Histórico": dica=f"{d['operador']}  •  {d['conferido_em']}"
        self.dica.config(text=dica.replace("_"," "))
        for k,v in self.vars.items():
            valor=d.get(k) or ""
            if k=="data_entrega" and valor:
                try:valor=data(valor).strftime("%d/%m/%Y")
                except ValueError:valor=""
            if k=="tipo_ocorrencia" and not valor and d.get("possui_ocorrencia") is not True: valor=tipos[0]
            v.set(valor)
        self.auto.set("Recebimento do e-mail: "+(item["recebido"][:10] or "sem informação"))
        if self.f!="Histórico" and not item["recebido"]:
            self.auto.set("Informe o recebimento ao confirmar.")
        try:
            self.im=abrir(item)
        except Exception as e:
            self.auto.set(f"Não foi possível exibir o original. {e}")
            return
        self.escala=1
        self.desenhar()
        if self.f!="Histórico":
            for k,a in self.inputs.items():a.config(state="readonly" if k=="tipo_ocorrencia" else "normal")
            self.separar_btn.config(state="normal",text="Atualizar pendência" if self.f=="Pendências salvas" else "Registrar pendência")
            self.ok.config(state="normal")
            self.extra.config(state="normal")
            self.base=self.valores()

    def separar(self):
        if self.base is None or self.im is None or self.f=="Histórico":return
        from tkinter.simpledialog import askstring
        motivo=askstring("Pendência de conferência","Por que não foi possível confirmar? Ex.: NF ilegível",
                         parent=self.r,initialvalue=self.item["orig"].get("motivo","") if self.f=="Pendências salvas" else "")
        if motivo is None:return
        try:self.hist.separar(self.item,self.valores(),motivo)
        except Exception as e:
            mb.showerror("Registro de pendência",str(e))
            return
        self.atualizar(self.idx)
        self.msg.set("Pendência salva. Para concluir, abra Pendências salvas e confirme os dados.")

    def adicionar(self):
        if self.base is None or not self.confirmar_saida(): return
        import uuid
        self.item=dict(self.item,id=self.item["sha"]+"/extra/"+uuid.uuid4().hex)
        for k,v in self.vars.items(): v.set(tipos[0] if k=="tipo_ocorrencia" else "")
        self.dica.config(text="NF adicional da mesma página. O item anterior continua na fila.")
        self.base=self.valores()
        self.inputs["numero_nf"].focus_set()

    def pular(self):
        if self.fila and self.confirmar_saida():self.mostrar((self.idx+1)%len(self.fila))

    def salvar(self):
        if self.base is None or self.im is None or self.f=="Histórico": return
        try:
            if not self.hist.root.is_dir() and self.hist.root!=BASE/"Canhotos":
                raise ValueError("Destino indisponível. Verifique a sincronização ou selecione outra pasta.")
            if not self.item["recebido"]:
                s=askstring("Recebido em","Data de recebimento do e-mail (dd/mm/aaaa)",parent=self.r)
                if not s:return
                try:dt=data(s)
                except ValueError:raise ValueError("Confira a data de recebimento.")
                if dt>date.today():raise ValueError("Recebimento futuro.")
                self.item["recebido"]=dt.isoformat()
                self.auto.set("Recebimento informado: "+s)
            self.hist.salvar(self.item,self.valores())
        except Exception as e:
            if self.auto.get().startswith("Recebimento informado"):
                self.item["recebido"]=""
                self.auto.set("Informe o recebimento ao confirmar.")
            mb.showerror("Confira os dados",str(e))
            return
        registro=self.hist.salvos[self.item["id"]]
        for i in self.itens:
            if i["sha"]==self.item["sha"] and not i["recebido"]:i["recebido"]=self.item["recebido"]
        self.atualizar(self.idx)
        self.msg.set("Excel local atualizado   •   "+registro["destino"])

    def exportar(self):
        if not self.hist.p.exists():
            mb.showinfo("Excel local","O controle será criado no primeiro registro.")
            return
        mb.showinfo("Excel local","Feche a planilha antes de confirmar outro item.\n"+str(self.hist.p))
        os.startfile(str(self.hist.p))

    def girar(self):
        if self.im is not None:
            self.im=self.im.transpose(Image.Transpose.ROTATE_270)
            self.zoom(0)

    def zoom(self,fator):
        if self.im is None:return
        self.escala=max(.5,min(7,self.escala*fator)) if fator else 1
        self.desenhar()

    def redesenhar(self,e):
        if self.timer:self.r.after_cancel(self.timer)
        self.timer=self.r.after(90,self.desenhar)

    def desenhar(self):
        if self.im is None:return
        w,h=self.cv.winfo_width(),self.cv.winfo_height()
        a,b=self.im.size
        esc=min(4200/max(a,b),self.escala*min(w/a,h/b))
        x,y=max(1,int(a*esc)),max(1,int(b*esc))
        self.foto=ImageTk.PhotoImage(self.im.resize((x,y),Image.Resampling.LANCZOS))
        self.cv.delete("all")
        self.cv.create_image(max(w,x)//2,max(h,y)//2,image=self.foto)
        self.cv.configure(scrollregion=(0,0,max(w,x),max(h,y)))
        self.cv.xview_moveto(0)
        self.cv.yview_moveto(0)

if __name__=="__main__":
    try:
        if os.name=="nt":
            import msvcrt
            BASE.mkdir(parents=True,exist_ok=True)
            trava=(BASE/".sessao").open("a+b")
            trava.seek(0)
            try:msvcrt.locking(trava.fileno(),msvcrt.LK_NBLCK,1)
            except OSError:raise RuntimeError("Já existe uma sessão aberta. Use a janela de conferência atual.")
        janela=tk.Tk()
        Tela(janela)
        janela.mainloop()
    except Exception as exc:
        mb.showerror("Conferência POD",str(exc))
