"""Carga de degelo a gás quente — estimativa psicrométrica para dimensionamento
preliminar de tubulação. NÃO faz parte do cálculo de carga térmica (Q1-Q9).
"""
import math
from .infiltracao import pressao_barometrica, PRESSAO_ATM_PA, R_AR_SECO

_CP_GELO = 0.5       # kcal/(kg·°C)
_L_FUSAO_GELO = 80.0  # kcal/kg
_CP_AGUA = 1.0        # kcal/(kg·°C)
_TEMP_FINAL_DEGELO = 2.0  # °C — gelo levado até água a +2°C


def _pressao_saturacao(temp_c):
    """Pressão de saturação (Pa) — Magnus (mesma fórmula de infiltracao._psicrometria)."""
    return 610.94 * math.exp(17.625 * temp_c / (temp_c + 243.04))


def calor_degelo_gas_quente(temp_interna, ur_pct, temp_evaporacao,
                             vazao_ar_m3h, qtd_degelo_dia,
                             tempo_degelo_min, altitude_m=0):
    """Estimativa psicrométrica da carga de degelo a gás quente.

    Calcula a massa de gelo acumulada entre ciclos de degelo a partir da
    diferença de umidade absoluta (Δω) entre o ar da câmara e o ar saturado
    na temperatura de evaporação, multiplicada pela vazão de ar e pelo
    período entre degelos (24 / (qtd_degelo_dia / 2)).

    Energia = massa × (sensível gelo + latente fusão + sensível água até +2°C).

    Retorna dict {kcal_ciclo, kcal_h} ou None se dados insuficientes ou
    inaplicável (evaporação ≥ 0°C, degelos < 2/dia).
    """
    if temp_interna is None or temp_evaporacao is None:
        return None
    if not ur_pct or ur_pct <= 0:
        return None
    if not vazao_ar_m3h or vazao_ar_m3h <= 0:
        return None
    if not qtd_degelo_dia or qtd_degelo_dia < 2:
        return None
    if not tempo_degelo_min or tempo_degelo_min <= 0:
        return None
    if temp_evaporacao >= 0:
        return None

    pressao = pressao_barometrica(altitude_m)

    ps_entrada = _pressao_saturacao(temp_interna)
    pv_entrada = (ur_pct / 100.0) * ps_entrada
    w_entrada = 0.622 * pv_entrada / max(pressao - pv_entrada, 1.0)

    ps_saida = _pressao_saturacao(temp_evaporacao)
    w_saida = 0.622 * ps_saida / max(pressao - ps_saida, 1.0)

    delta_w = w_entrada - w_saida
    if delta_w <= 0:
        return None

    rho_ar = pressao / (R_AR_SECO * (temp_interna + 273.15))

    periodo_h = 48.0 / qtd_degelo_dia

    massa_gelo_kg = vazao_ar_m3h * rho_ar * delta_w * periodo_h

    if temp_interna < 0:
        q_por_kg = (_CP_GELO * abs(temp_interna)
                    + _L_FUSAO_GELO
                    + _CP_AGUA * _TEMP_FINAL_DEGELO)
    else:
        q_por_kg = _L_FUSAO_GELO + _CP_AGUA * _TEMP_FINAL_DEGELO

    kcal_ciclo = massa_gelo_kg * q_por_kg
    kcal_h = kcal_ciclo / (tempo_degelo_min / 60.0)

    return {"kcal_ciclo": round(kcal_ciclo, 1), "kcal_h": round(kcal_h, 1)}
