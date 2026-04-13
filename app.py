import streamlit as st
import pandas as pd
import pdfplumber
import re
from fpdf import FPDF
import io
import os

# ==========================================
# 1. CONFIGURACIÓN Y DISEÑO DEL PORTAL (INACTO)
# ==========================================
st.set_page_config(page_title="Corporativo Ciocca", layout="wide")

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Montserrat:wght@800&display=swap');

.ciocca-header { 
    color: #01215A; 
    font-family: 'Montserrat', sans-serif;
    font-weight: 800; 
    font-size: 4.5vw; 
    text-align: center; 
    margin: 20px 0px;
    line-height: 1.2;
    width: 100%;
    display: block;
}

[data-testid="stMetricValue"] {
    color: #01215A !important;
    font-size: 35px !important;
    font-weight: 800 !important;
}

.stDownloadButton > button {
    background-color: #01215A !important;
    color: white !important;
    height: 60px !important; 
    width: 100% !important;
    border-radius: 4px !important;
    border: none !important;
    font-size: 22px !important;
    font-weight: 800 !important;
    transition: 0.3s;
}

.stDownloadButton > button:hover {
    background-color: #DD3388 !important;
    box-shadow: 0 4px 15px rgba(221, 51, 136, 0.4);
}
</style>
""", unsafe_allow_html=True)

st.markdown('<div class="ciocca-header">CORPORATIVO CIOCCA ASESORES</div>', unsafe_allow_html=True)

# ==========================================
# 2. BLOQUES DE EXTRACCIÓN (INTACTOS)
# ==========================================
COBS = {
    "Daños Materiales": ["daños materiales", "daño material", "colisiones"],
    "Cristales": ["crystals", "cristales", "rotura de cristales", "cristales y espejos"],
    "Robo Total": ["robo total", "robo"],
    "Responsabilidad Civil": ["responsabilidad civil", "rc luc", "daños a terceros", "límite único y combinado", "rc básica"],
    "RC Personas en Exceso": ["personas en exceso", "rc exceso", "muerte de personas", "rc fallecimiento", "fallecimiento de terceros", "rc complementaria"],
    "Gastos Médicos": ["gastos medicos", "gastos médicos", "gmo", "ocupantes", "gastos med."],
    "Defensa Legal": ["defensa legal", "asistencia legal", "defensa jurídica", "asistencia jurídica", "gastos legales", "asesoría jurídica", "jurídica"],
    "Asistencia": ["servicios de asistencia", "asistencia en viaje", "asistencia vial", "auxilio vial"],
    "Reparación en Agencia": ["reparación en agencia", "reparacion en agencia"],
    "Accidentes Conductor": ["muerte del conductor", "accidente automovilistico", "accidentes al conductor", "muerte accidental al conductor", "acc. conductor", "muerte conductor x accidente", "accidentes automovilísticos al conductor"],
    "Auto Consentido": ["auto consentido", "auto sustituto", "valor comercial +10", "auto siempre"],
    "Multas y Corralones": ["multas", "corralon", "corralón", "gastos por transporte y pension"]
}

def procesar_axa(txt, tl):
    datos, tot = {}, "0.00"
    lineas = [l.strip() for l in txt.split('\n') if l.strip()]
    tp_limpio = tl.replace(" ", "").replace("$", "")
    res_tot = re.findall(r"(?:totalanual|primatotal|totalapagar).*?(\d{1,3}(?:,\d{3})*(?:\.\d{2}))", tp_limpio)
    if res_tot: tot = res_tot[-1]
    val_total_n = float(tot.replace(",", "")) if tot != "0.00" else 0
    for i, lin in enumerate(lineas):
        l_low = lin.lower()
        for est, sin in COBS.items():
            if any(s in l_low for s in sin):
                if est in ["Multas y Corralones", "Auto Consentido"]:
                    bloque_f = " ".join(lineas[i:i+2]).lower()
                    cifras_f = re.findall(r'(\d{1,3}(?:,\d{3})+(?:\.\d{2})?)', bloque_f)
                    if cifras_f: datos[est] = f"${cifras_f[0].replace('.00', '')}"
                    else: datos[est] = "Amparada"
                    continue
                if est == "Accidentes Conductor": continue
                if est == "Cristales": datos[est] = "Amparada"; continue
                cifras = re.findall(r'(\d{1,3}(?:,\d{3})+(?:\.\d{2})?)', lin)
                v = "No Amparada"
                if "valor comercial" in l_low: v = "Valor Comercial"
                elif cifras: v = f"${cifras[0].replace('.00', '')}"
                if est in ["Daños Materiales", "Robo Total"]:
                    pcts = re.findall(r'(\d{1,2})\s*%', lin)
                    val_pct = [p for p in pcts if p != "20"]
                    if val_pct: v = f"{v} / Deducible: {val_pct[0]}%"
                    elif len(cifras) > 1: v = f"{v} / Deducible: ${cifras[1].replace('.00', '')}"
                if est not in datos or datos[est] == "No Amparada": datos[est] = v
    p_acc = r"(?:accidentes.*?conductor|muerte.*?conductor).*?(\d{1,3}(?:,\d{3})+(?:\.\d{2})?)"
    res_acc = re.findall(p_acc, tl.replace("\n", " "))
    if res_acc:
        for r in res_acc:
            num_acc = float(r.replace(",", ""))
            if 9000 < num_acc < 800000 and abs(num_acc - val_total_n) > 50:
                datos["Accidentes Conductor"] = f"${r.replace('.00', '')}"; break
    if any(s in tl for s in COBS["Defensa Legal"]): datos["Defensa Legal"] = "Amparada"
    if any(s in tl for s in COBS["Asistencia"]): datos["Asistencia"] = "Amparada"
    return datos, tot

def procesar_hdi(txt, tl):
    datos_hdi, tot_hdi = {}, "0.00"
    lineas = txt.split('\n')
    for est, sin in COBS.items():
        v = "No Amparada"
        for i, lin in enumerate(lineas):
            l_low = lin.lower()
            encontrado = ("accidentes" in l_low and "conductor" in l_low) if est == "Accidentes Conductor" else any(s in l_low for s in sin)
            if encontrado:
                if est == "Auto Consentido":
                    bloque_a = " ".join(lineas[i:i+2]).lower()
                    if "auto siempre" in bloque_a:
                        v = "Amparada"
                        break
                bloque = " ".join(lineas[i:i+4]).lower()
                if est in ["Defensa Legal", "Asistencia", "Cristales"]: v = "Amparada"; break
                cifras = re.findall(r'(\d{1,3}(?:,\d{3})+(?:\.\d{2})?)', bloque)
                if est == "Responsabilidad Civil" and cifras:
                    nums = [float(c.replace(",", "")) for c in cifras]
                    v = f"${cifras[nums.index(max(nums))].replace('.00', '')}"
                elif est in ["Gastos Médicos", "Accidentes Conductor"] and cifras:
                    nums = [float(c.replace(",", "")) for c in cifras]
                    validas = [n for n in nums if n < 800000]
                    v = f"${cifras[nums.index(max(validas))].replace('.00', '')}" if validas else f"${cifras[nums.index(min(nums))].replace('.00', '')}"
                elif est in ["Daños Materiales", "Robo Total"]:
                    if "comercial" in bloque: v = "Valor Comercial"
                    elif cifras: v = f"${cifras[0].replace('.00', '')}"
                    pcts = re.findall(r'(\d{1,2})\s*%', bloque)
                    if pcts: v = f"{v} / Deducible: {pcts[0]}%"
                else:
                    if cifras: v = f"${cifras[0].replace('.00', '')}"
                break
        datos_hdi[est] = v
    if "Daños Materiales" in datos_hdi and datos_hdi["Daños Materiales"] != "No Amparada": datos_hdi["Cristales"] = "Amparada"
    for i, lin in enumerate(lineas):
        l_check = lin.lower()
        if "total a pagar" in l_check or "totalanual" in l_check.replace(" ",""):
            bloque_t = " ".join(lineas[i:i+3]).lower()
            cifras_t = re.findall(r'(\d{1,3}(?:,\d{3})+(?:\.\d{2}))', bloque_t)
            if cifras_t:
                tot_hdi = cifras_t[-1]
                break
    return datos_hdi, tot_hdi

def procesar_qualitas(txt, tl):
    datos_q, tot_q = {}, "0.00"
    lineas = txt.split('\n')
    for i, lin in enumerate(lineas):
        l_low = lin.lower().strip()
        for est, sinonimos in COBS.items():
            if any(s in l_low for s in sinonimos):
                if est == "Multas y Corralones":
                    bloque_m = " ".join(lineas[i:i+3]).lower()
                    cifras_m = re.findall(r'(\d{1,3}(?:,\d{3})+(?:\.\d{2})?)', bloque_m)
                    if cifras_m: datos_q[est] = f"${cifras_m[0].replace('.00', '')}"
                    else: datos_q[est] = "Amparada"
                    continue
                if est in ["Defensa Legal", "Asistencia", "Cristales"]: datos_q[est] = "Amparada"; continue
                if est in ["Daños Materiales", "Robo Total"]:
                    bloque_corto = " ".join(lineas[i:i+2]).lower()
                    valor = "Valor Comercial" if "valor comercial" in bloque_corto else (f"${re.findall(r'(\d{1,3}(?:,\d{3})+(?:\.\d{2})?)', bloque_corto)[0].replace('.00', '')}" if re.findall(r'(\d{1,3}(?:,\d{3})+(?:\.\d{2})?)', bloque_corto) else "No Amparada")
                    pcts = re.findall(r'(\d{1,2})\s*%', bloque_corto)
                    if pcts: valor = f"{valor} / Deducible: {pcts[0]}%"
                    if est not in datos_q or datos_q[est] == "No Amparada": datos_q[est] = valor
                else:
                    bloque_largo = " ".join(lineas[max(0, i):i+5]).lower()
                    cifras = re.findall(r'(\d{1,3}(?:,\d{3})+(?:\.\d{2})?)', bloque_largo)
                    if cifras:
                        if est in ["Responsabilidad Civil", "Gastos Médicos", "Accidentes Conductor"]:
                            nums = [float(c.replace(",", "")) for c in cifras]
                            valor = f"${cifras[nums.index(max(nums))].replace('.00', '')}"
                        else: valor = f"${cifras[0].replace('.00', '')}"
                        if est not in datos_q or datos_q[est] == "No Amparada": datos_q[est] = valor
    if "Daños Materiales" in datos_q and datos_q["Daños Materiales"] != "No Amparada": datos_q["Cristales"] = "Amparada"
    tp = tl.replace(" ", "").replace("$", "")
    res = re.findall(r"(?:totalapagar|primatotal|importetotal|total).*?(\d{1,3}(?:,\d{3})*(?:\.\d{2}))", tp)
    if res: tot_q = res[-1]
    return datos_q, tot_q

def procesar_potosi(txt, tl):
    datos_p, tot_p = {}, "0.00"
    texto_limpio = txt.lower().replace('\n', '  ')
    for est, sinonimos in COBS.items():
        v = "No Amparada"
        for s in sinonimos:
            if s in texto_limpio:
                idx = texto_limpio.find(s)
                frag = texto_limpio[idx:idx+160]
                if est in ["Daños Materiales", "Robo Total"]:
                    if "comercial" in frag: v = "Valor Comercial"
                    else:
                        cifras = re.findall(r'(\d{1,3}(?:,\d{3})+(?:\.\d{2})?)', frag)
                        if cifras:
                            for c in cifras:
                                if float(c.replace(",", "")) < 900000: v = f"${c.replace('.00', '')}"; break
                            if v == "No Amparada": v = f"${cifras[0].replace('.00', '')}"
                    pcts = re.findall(r'(\d{1,2})\s*%', frag)
                    if pcts: v = f"{v} / Deducible: {pcts[0]}%"
                elif est in ["Responsabilidad Civil", "Gastos Médicos"]:
                    cifras = re.findall(r'(\d{1,3}(?:,\d{3})+(?:\.\d{2})?)', frag)
                    if cifras:
                        nums = [float(c.replace(",", "")) for c in cifras]
                        v = f"${cifras[nums.index(max(nums))].replace('.00', '')}"
                else:
                    if est in ["Defensa Legal", "Asistencia", "Cristales"]: v = "Amparada"
                    else:
                        cifras = re.findall(r'(\d{1,3}(?:,\d{3})+(?:\.\d{2})?)', frag)
                        if cifras: v = f"${cifras[0].replace('.00', '')}"
                break
        datos_p[est] = v
    if "Daños Materiales" in datos_p and datos_p["Daños Materiales"] != "No Amparada": datos_p["Cristales"] = "Amparada"
    tp = tl.replace(" ", "").replace("$", "")
    res = re.findall(r"(?:totalapagar|primatotal|totalanual|importe).*?(\d{1,3}(?:,\d{3})*(?:\.\d{2}))", tp)
    if res: tot_p = res[-1]
    return datos_p, tot_p

def procesar_maps(txt, tl):
    datos_m, tot_m = {}, "0.00"
    texto_full = " ".join(txt.split()).lower()
    lineas = [l.strip() for l in txt.split('\n') if l.strip()]
    for est, sin in COBS.items():
        v = "No Amparada"
        if est == "Gastos Médicos":
            match_g = re.search(r"gastos.*?(\d{1,3}(?:,\d{3})+(?:\.\d{2})?)", texto_full)
            if match_g:
                cifra = match_g.group(1)
                if 10000 <= float(cifra.replace(",","")) <= 1000000:
                    v = f"${cifra.replace('.00','')}"
        if v == "No Amparada":
            for i, lin in enumerate(lineas):
                if any(s in lin.lower() for s in sin):
                    bloque = " ".join(lineas[i:i+4]).lower()
                    if est in ["Defensa Legal", "Asistencia", "Cristales"]: v = "Amparada"; break
                    cifras = re.findall(r'(\d{1,3}(?:,\d{3})+(?:\.\d{2})?)', bloque)
                    if cifras:
                        nums = [float(c.replace(",", "")) for c in cifras]
                        if est in ["Daños Materiales", "Robo Total"]:
                            base = "Valor Comercial" if "comercial" in bloque else f"${cifras[0].replace('.00','')}"
                            pcts = re.findall(r'(\d{1,2})\s*%', bloque)
                            v = f"{base} / Deducible: {pcts[0]}%" if pcts else base
                        else: v = f"${cifras[nums.index(max(nums))].replace('.00', '')}"
                    break
        datos_m[est] = v
    tp_limpio = tl.replace(" ", "")
    res = re.findall(r"totalanual.*?(\d{1,3}(?:,\d{3})+(?:\.\d{2}))", tp_limpio)
    if res: tot_m = res[-1]
    return datos_m, tot_m

def extraer(arc):
    txt = ""
    try:
        with pdfplumber.open(arc) as pdf:
            for p in pdf.pages: txt += (p.extract_text() or "") + "\n"
        tl, nom = txt.lower(), arc.name.lower()
        if "axa" in tl or "axa" in nom: comp, f = "AXA", procesar_axa
        elif "hdi" in tl or "hdi" in nom: comp, f = "HDI", procesar_hdi
        elif "qualitas" in tl or "qualitas" in nom: comp, f = "Qualitas", procesar_qualitas
        elif "potosi" in tl or "potosi" in nom: comp, f = "Potosi", procesar_potosi
        elif "maps" in tl or "maps" in nom: comp, f = "MAPS", procesar_maps
        else: comp, f = "OTRO", procesar_axa
        datos, tot = f(txt, tl)
        return comp, datos, tot
    except: return "Error", {}, "0.00"

# ==========================================
# 3. GENERACIÓN DEL PDF (MEJORAS VISUALES)
# ==========================================
class RoundedPDF(FPDF):
    def rounded_rect(self, x, y, w, h, r, style=''):
        k = self.k
        hp = self.h
        if style == 'F': op = 'f'
        elif style == 'FD' or style == 'DF': op = 'B'
        else: op = 'S'
        my_arc = 4/3 * (pow(2, 0.5) - 1) * r
        self._out('%.2f %.2f m' % ((x + r) * k, (hp - y) * k))
        xc = x + w - r
        yc = y + r
        self._out('%.2f %.2f l' % (xc * k, (hp - y) * k))
        self._arc(xc + r, yc - r, xc + r, yc, xc + my_arc, yc - r, xc + r, yc - my_arc)
        yc = y + h - r
        self._out('%.2f %.2f l' % ((x + w) * k, (hp - yc) * k))
        self._arc(xc + r, yc + r, xc, yc + r, xc + r, yc + my_arc, xc + my_arc, yc + r)
        xc = x + r
        self._out('%.2f %.2f l' % (xc * k, (hp - (y + h)) * k))
        self._arc(xc - r, yc + r, xc - r, yc, xc - my_arc, yc + r, xc - r, yc + my_arc)
        yc = y + r
        self._out('%.2f %.2f l' % (x * k, (hp - yc) * k))
        self._arc(xc - r, yc - r, xc, yc - r, xc - r, yc - my_arc, xc - my_arc, yc - r)
        self._out(op)

    def _arc(self, x1, y1, x2, y2, x3, y3, x4, y4):
        hp = self.h
        k = self.k
        self._out('%.2f %.2f %.2f %.2f %.2f %.2f c' % (x3 * k, (hp - y3) * k, x4 * k, (hp - y4) * k, x2 * k, (hp - y2) * k))

def generar_pdf_file(df_final, modelo_auto):
    pdf = RoundedPDF()
    pdf.add_page(orientation='L')
    pdf.set_fill_color(245, 247, 250)
    pdf.rect(0, 0, 297, 210, 'F')

    pdf.set_fill_color(1, 33, 90)
    pdf.rect(0, 0, 297, 40, 'F')
    
    logo_file = "logo.png"
    if os.path.exists(logo_file):
        pdf.image(logo_file, x=12, y=10.5, h=17.5) 
    
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Arial", 'B', 15)
    pdf.set_xy(0, 12) 
    pdf.cell(0, 10, "COMPARATIVO COTIZACIONES DE SEGUROS", 0, 1, 'C')
    
    # Cambio: Quité la 'B' (negrita) para que sea delgada y añadí el link
    pdf.set_font("Arial", '', 12) 
    pdf.set_xy(210, 18)
    pdf.cell(75, 4, "CORPORATIVOCIOCCA.COM", 0, 0, 'R', link="https://www.corporativociocca.com")
    
    if modelo_auto:
        pdf.set_font("Arial", 'I', 10)
        pdf.set_text_color(200, 200, 200)
        pdf.set_xy(0, 21)
        pdf.cell(0, 8, f"Unidad: {modelo_auto.upper()}", 0, 1, 'C')

    margin_l = 10
    total_w = 277
    n_comp = len(df_final.columns)
    col_labels_w = 52 
    card_w = (total_w - col_labels_w - (n_comp * 3)) / n_comp
    
    y_start = 50
    h_row = 11
    card_h = (len(df_final.index) * h_row) + 24 

    pdf.set_fill_color(255, 255, 255)
    pdf.rounded_rect(margin_l, y_start, col_labels_w, card_h, 4, 'F')
    pdf.set_fill_color(240, 242, 245)
    pdf.rounded_rect(margin_l, y_start, col_labels_w, 20, 4, 'F')
    pdf.set_text_color(1, 33, 90)
    pdf.set_font("Arial", 'B', 11) 
    pdf.set_xy(margin_l, y_start + 7)
    pdf.cell(col_labels_w, 6, "COBERTURAS", 0, 0, 'C')

    curr_y = y_start + 23 
    pdf.set_font("Arial", 'B', 10) 
    for index in df_final.index:
        if str(index).upper() != "TOTAL A PAGAR":
            pdf.set_xy(margin_l + 4, curr_y)
            pdf.cell(col_labels_w - 8, h_row, str(index), 0, 0, 'L')
            curr_y += h_row

    icon_map = {"AXA": "logo_axa.png", "QUALITAS": "logo_qualitas.png", "MAPS": "logo_maps.png", "POTOSI": "logo_elpotosi.png", "HDI": "logo_hdi.png"}
    x_offset = margin_l + col_labels_w + 3
    
    for col_name in df_final.columns:
        pdf.set_fill_color(255, 255, 255)
        pdf.rounded_rect(x_offset, y_start, card_w, card_h, 4, 'F')
        pdf.set_fill_color(240, 242, 245)
        pdf.rounded_rect(x_offset, y_start, card_w, 20, 4, 'F')
        
        comp_n = str(col_name).upper()
        icon_f = icon_map.get(comp_n, f"logo_{comp_n.lower()}.png")
        if os.path.exists(icon_f):
            pdf.image(icon_f, x=x_offset + (card_w/2) - 8, y=y_start + 2, w=16)
        else:
            pdf.set_xy(x_offset, y_start + 7)
            pdf.set_font("Arial", 'B', 12) 
            pdf.set_text_color(1, 33, 90)
            pdf.cell(card_w, 6, comp_n, 0, 0, 'C')
            
        curr_y_card = y_start + 24 
        for idx_row, val in df_final[col_name].items():
            if str(idx_row).upper() == "TOTAL A PAGAR": continue
            v_text = str(val).replace(" / ", "\n")
            pdf.set_xy(x_offset, curr_y_card)
            if "No Amparada" in v_text: 
                pdf.set_text_color(180, 180, 180); pdf.set_font("Arial", '', 9)
            elif "Amparada" in v_text: 
                pdf.set_text_color(20, 130, 20); pdf.set_font("Arial", 'B', 9.5)
            else: 
                pdf.set_text_color(60, 60, 60); pdf.set_font("Arial", 'B', 9.5)
            pdf.multi_cell(card_w, 4.5, v_text, 0, 'C')
            curr_y_card += h_row
            
        total_val = df_final.at["TOTAL A PAGAR", col_name]
        pdf.set_fill_color(1, 33, 90)
        pdf.rounded_rect(x_offset, y_start + card_h - 15, card_w, 15, 4, 'F')
        pdf.set_xy(x_offset, y_start + card_h - 15)
        pdf.set_text_color(255, 255, 255); pdf.set_font("Arial", 'B', 8.5)
        pdf.cell(card_w, 6, "PRIMA TOTAL", 0, 1, 'C')
        pdf.set_xy(x_offset, y_start + card_h - 9.5) 
        pdf.set_text_color(221, 51, 136); pdf.set_font("Arial", 'B', 15) 
        pdf.cell(card_w, 7, str(total_val), 0, 0, 'C')
        x_offset += card_w + 3

    return pdf.output(dest='S').encode('latin-1', 'ignore')

# ==========================================
# 4. INTERFAZ DE USUARIO (INTACTA)
# ==========================================
modelo_carro = st.text_input("🚗 Modelo del Carro", placeholder="Ej: Honda CR-V 2022")
archivos = st.file_uploader("Subir archivos PDF", type="pdf", accept_multiple_files=True)

if archivos:
    noms_pdf, lc = [], list(COBS.keys())
    md = {c: [] for c in lc}
    tots = []
    for a in archivos:
        comp, datos, total = extraer(a)
        noms_pdf.append(comp) 
        tots.append(total)
        for c in lc:
            md[c].append(datos.get(c, "No Amparada"))

    df_preview = pd.DataFrame(md, index=noms_pdf).T
    coberturas_activas = df_preview.apply(lambda row: any(str(val) != "No Amparada" for val in row), axis=1)
    df_filtrado = df_preview[coberturas_activas]

    st.dataframe(df_filtrado, use_container_width=True)
    st.write("---")
    st.markdown('<p style="color:#01215A; font-weight:800; font-size:24px;">📊 TOTALES A PAGAR POR COMPAÑÍA</p>', unsafe_allow_html=True)
    cols_p = st.columns(len(archivos))
    for idx, t_val in enumerate(tots):
        cols_p[idx].metric(label=noms_pdf[idx], value=f"${t_val}")

    df_exp = df_filtrado.copy()
    df_exp.loc["TOTAL A PAGAR"] = [f"${t}" for t in tots]
    pdf_bytes = generar_pdf_file(df_exp, modelo_carro)
    
    st.write("---")
    st.download_button(
        label="GENERAR Y DESCARGAR",
        data=pdf_bytes,
        file_name=f"Comparativa_{modelo_carro}.pdf",
        mime="application/pdf"
    )
