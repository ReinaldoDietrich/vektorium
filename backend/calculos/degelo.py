"""Carga de degelo a gás quente — informativo para dimensionamento de tubulação.
NÃO faz parte do cálculo de carga térmica (Q1-Q9).
"""

_L_FUSAO_GELO = 80.0  # kcal/kg


def calor_degelo_gas_quente(comprimento_mm, largura_mm, altura_mm,
                             fator_cubico_pct, densidade_gelo_kgm3,
                             tempo_degelo_min):
    """Calcula carga de degelo a gás quente (kcal/ciclo e kcal/h potência).

    Volume do forçador × fator cúbico = volume de gelo.
    Massa de gelo = volume × densidade.
    kcal/ciclo = massa × calor latente de fusão.
    Potência (kcal/h) = kcal/ciclo / (tempo / 60).

    Retorna dict {kcal_ciclo, kcal_h} ou None se dados insuficientes.
    """
    if not comprimento_mm or not largura_mm or not altura_mm:
        return None
    if not fator_cubico_pct or fator_cubico_pct <= 0:
        return None
    if not densidade_gelo_kgm3 or densidade_gelo_kgm3 <= 0:
        return None
    if not tempo_degelo_min or tempo_degelo_min <= 0:
        return None

    volume_forcador_m3 = (comprimento_mm * largura_mm * altura_mm) / 1_000_000_000
    volume_gelo_m3 = volume_forcador_m3 * (fator_cubico_pct / 100)
    massa_gelo_kg = volume_gelo_m3 * densidade_gelo_kgm3
    kcal_ciclo = massa_gelo_kg * _L_FUSAO_GELO
    kcal_h = kcal_ciclo / (tempo_degelo_min / 60)

    return {"kcal_ciclo": round(kcal_ciclo, 1), "kcal_h": round(kcal_h, 1)}
