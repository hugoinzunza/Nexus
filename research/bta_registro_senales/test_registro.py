"""Pruebas del evaluador con velas sintéticas (sin red)."""
import registro as R

LARGO = {"lado": "l", "t1": 0, "t2": 0, "E": 100.0, "stop": 2.0, "tp": 6.0,
         "SL": 98.0, "TP": 106.0}
CORTO = {"lado": "s", "t1": 0, "t2": 0, "E": 100.0, "stop": 2.0, "tp": 6.0,
         "SL": 102.0, "TP": 94.0}
M = 60_000


def vista(caja, t=0):
    return {"ev": "primera_vista", "id": "x", "t_ms": t, "foto_anterior_ms": None,
            "caja": caja, "clase": "pendiente"}


def v(i, h, l):
    return (i * M, 0.0, h, l, 0.0)


def test_sin_toque_sigue_pendiente():
    r = R.evaluar_caja([vista(LARGO)], [v(1, 105, 101), v(2, 104, 100.5)])
    assert r["estado"] == "pendiente" and "R_bruto" not in r


def test_largo_llena_y_llega_al_tp():
    r = R.evaluar_caja([vista(LARGO)], [v(1, 103, 100), v(2, 106, 101)])
    assert (r["estado"], r["R_bruto"]) == ("TP", 3.0)
    assert r["R_neto"] == round(3.0 - 0.001 * 100 / 2, 2)


def test_en_la_vela_del_llenado_no_cuenta_el_tp():
    r = R.evaluar_caja([vista(LARGO)], [v(1, 107, 100)])
    assert r["estado"] == "abierta"
    r = R.evaluar_caja([vista(LARGO)], [v(1, 107, 97)])
    assert (r["estado"], r["R_bruto"]) == ("SL", -1.0)


def test_misma_vela_sl_y_tp_cuenta_sl():
    r = R.evaluar_caja([vista(LARGO)], [v(1, 101, 100), v(2, 107, 97)])
    assert r["estado"] == "SL"


def test_corto_es_el_espejo():
    r = R.evaluar_caja([vista(CORTO)], [v(1, 100, 99), v(2, 99, 94)])
    assert (r["estado"], r["R_bruto"]) == ("TP", 3.0)
    r = R.evaluar_caja([vista(CORTO)], [v(1, 100, 99), v(2, 102, 99)])
    assert r["estado"] == "SL"


def test_la_penetracion_exige_pasar_la_entrada():
    velas = [v(1, 103, 100.0), v(2, 106, 101)]
    assert R.evaluar_caja([vista(LARGO)], velas, 0)["estado"] == "TP"
    assert R.evaluar_caja([vista(LARGO)], velas, 2)["estado"] == "pendiente"
    velas = [v(1, 103, 99.97), v(2, 106, 101)]
    assert R.evaluar_caja([vista(LARGO)], velas, 2)["estado"] == "TP"


def test_caja_borrada_antes_de_llenarse_queda_retirada():
    ida = {"ev": "desaparece", "id": "x", "t_ms": 2 * M, "foto_anterior_ms": 0}
    r = R.evaluar_caja([vista(LARGO), ida], [v(1, 105, 101), v(3, 103, 99)])
    assert r["estado"] == "retirada_sin_llenar"
    # borrada después de la última vela disponible: igual queda retirada
    ida = {**ida, "t_ms": 9 * M}
    r = R.evaluar_caja([vista(LARGO), ida], [v(1, 105, 101)])
    assert r["estado"] == "retirada_sin_llenar"


def test_rige_el_ultimo_plan_visto_antes_del_llenado():
    nuevo = {**LARGO, "tp": 2.0, "TP": 102.0}
    cambio = {"ev": "cambio", "id": "x", "t_ms": 2 * M, "foto_anterior_ms": 0,
              "antes": LARGO, "despues": nuevo, "cambian_niveles": True}
    velas = [v(1, 105, 101), v(3, 101, 100), v(4, 102.5, 100.5)]
    r = R.evaluar_caja([vista(LARGO), cambio], velas)
    assert (r["estado"], r["R_bruto"]) == ("TP", 1.0)
    # un cambio visto DESPUÉS del llenado no altera el resultado, pero avisa
    cambio = {**cambio, "t_ms": 5 * M}
    r = R.evaluar_caja([vista(LARGO), cambio], velas + [v(6, 107, 101)])
    assert (r["estado"], r["R_bruto"]) == ("TP", 3.0)
    assert r["avisos"] == ["cambio_en_el_intervalo_del_llenado"]


def test_leer_cajas_y_contexto():
    doc = {"pos": "a,l,100,200,45379.8,5632,10634;b,s,100,200,48077.7,5842,5904",
           "zonas": "z,50,150,45370,44833.7,Discount POI",
           "lineas": "k,t,90,160,46440,46440,Bos ;q,t,90,160,1,2,"}
    c = R.leer_cajas(R.leer_foto(doc)[R.BTC])
    assert (c["a"]["SL"], c["a"]["TP"]) == (44816.6, 46443.2)
    assert (c["b"]["SL"], c["b"]["TP"]) == (48661.9, 47487.3)
    ctx = R.contexto(c["a"], doc)
    assert ctx["zonas_de_entrada"][0]["texto"] == "Discount POI"
    assert ctx["objetivo"]["id"] == "k"


def test_una_orden_caduca_a_los_14_dias_sin_llenarse():
    dia = 24 * 60
    r = R.evaluar_caja([vista(LARGO)], [v(1, 105, 101), v(14 * dia, 103, 99)])
    assert r["estado"] == "caducada_sin_llenar"
    r = R.evaluar_caja([vista(LARGO)], [v(14 * dia - 1, 103, 100)])
    assert r["estado"] == "abierta"


def test_clasificar_separa_lo_que_se_vio_antes_de_que_pasara():
    H = 3_600_000
    foto = 100 * H
    horas = [(h * H, 0.0, 105.0, 101.0, 0.0) for h in range(100)]
    fresca = {**LARGO, "t1": 90 * 3600}
    assert R.clasificar(fresca, foto, None, horas) == {"clase": "pendiente"}
    assert R.clasificar({**fresca, "E": -5.0}, foto, None, horas)["clase"] == "invalida"
    horas[95] = (95 * H, 0.0, 105.0, 99.5, 0.0)
    assert R.clasificar(fresca, foto, None, horas) == {
        "clase": "tocada_antes", "primer_toque_h_ms": 95 * H}
    # un toque ANTERIOR al borde izquierdo no cuenta: la zona viene de ahí
    assert R.clasificar({**fresca, "t1": 96 * 3600}, foto, None, horas)["clase"] == "pendiente"
    # borde izquierdo de hace más de 3 días y sin toque: dibujo antiguo
    vieja = {**LARGO, "t1": 20 * 3600, "E": 50.0}
    assert R.clasificar(vieja, foto, None, horas)["clase"] == "antigua_sin_toque"
    # …salvo que la foto anterior sea de entonces: apareció en ese intervalo
    assert R.clasificar(vieja, foto, 30 * H, horas)["clase"] == "pendiente"


def test_cada_simbolo_usa_su_propio_tick():
    doc = {"simbolos": {"BINANCE:ADAUSDT.P": {
        "t_pagina_ms": 1, "pricescale": 10000, "minmov": 1,
        "pos": "p,l,1,2,0.7004,279,426", "zonas": "", "lineas": ""}}}
    c = R.leer_cajas(R.leer_foto(doc)["BINANCE:ADAUSDT.P"])["p"]
    assert (c["E"], c["SL"], c["TP"]) == (0.7004, 0.6725, 0.743)
    assert (c["stop"], c["tp"]) == (0.0279, 0.0426)


def test_de_donde_salen_las_velas_de_cada_simbolo():
    assert R.fuente("BINANCE:ETHUSDT.P") == {
        "mercado": "futuros", "par": "ETHUSDT", "exacta": True}
    assert R.fuente("BINANCE:1000PEPEUSDT.P")["par"] == "1000PEPEUSDT"
    assert R.fuente("BINANCE:BTCUSDT") == {
        "mercado": "spot", "par": "BTCUSDT", "exacta": True}
    assert R.fuente("FOREXCOM:XAUUSD") == {
        "mercado": "futuros", "par": "XAUUSDT", "exacta": False}
    assert R.fuente("BITSTAMP:BTCUSD") is None
    assert R.fuente("CRYPTOCAP:USDT.D") is None


def test_un_dibujo_sin_puntos_es_una_caja_invalida():
    parte = {"pricescale": 1000, "minmov": 1, "pos": "e,s,0,0,,400,1782"}
    c = R.leer_cajas(parte)["e"]
    assert c["E"] == 0 and R.clasificar(c, 1, None, [])["clase"] == "invalida"


def test_el_libro_viejo_sin_simbolo_es_de_BTC():
    ev = [{"ev": "primera_vista", "id": "x", "t_ms": 1, "caja": LARGO},
          {"ev": "primera_vista", "id": "x", "t_ms": 2, "caja": CORTO,
           "simbolo": "BINANCE:ETHUSDT.P"}]
    e = R.estado(ev)
    assert set(e) == {(R.BTC, "x"), ("BINANCE:ETHUSDT.P", "x")}
