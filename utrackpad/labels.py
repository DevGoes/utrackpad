"""Nomes amigáveis dos gestos (usados na interface e nas notificações)."""

GESTURES = {
    "swipe3_left": ("Deslizar para a esquerda", "Três dedos ←"),
    "swipe3_right": ("Deslizar para a direita", "Três dedos →"),
    "swipe3_up": ("Deslizar para cima", "Três dedos ↑"),
    "swipe3_down": ("Deslizar para baixo", "Três dedos ↓"),
    "swipe4_left": ("Deslizar para a esquerda", "Quatro dedos ←"),
    "swipe4_right": ("Deslizar para a direita", "Quatro dedos →"),
    "swipe4_up": ("Deslizar para cima", "Quatro dedos ↑"),
    "swipe4_down": ("Deslizar para baixo", "Quatro dedos ↓"),
    "pinch4_in": ("Juntar o polegar e três dedos", "Pinça com quatro dedos"),
    "pinch4_out": ("Afastar o polegar e três dedos", "Abrir com quatro dedos"),
    "pinch3_in": ("Juntar três dedos", "Pinça com três dedos"),
    "pinch3_out": ("Afastar três dedos", "Abrir com três dedos"),
    "rotate_left": ("Girar no sentido anti-horário", "Dois dedos ↺"),
    "rotate_right": ("Girar no sentido horário", "Dois dedos ↻"),
    "twofinger_left": ("Deslizar dois dedos para a esquerda", "Movimento rápido ←"),
    "twofinger_right": ("Deslizar dois dedos para a direita", "Movimento rápido →"),
    "edge_right": ("Deslizar a partir da borda direita", "Dois dedos, da borda para dentro"),
    "force_click": ("Force Click", "Clicar e pressionar com mais força"),
    "pinch2_zoom": ("Pinça para zoom", "Dois dedos"),
}


def title(name):
    return GESTURES.get(name, (name, ""))[0]


def short(name):
    t, sub = GESTURES.get(name, (name, ""))
    return f"{sub} · {t}" if sub else t
