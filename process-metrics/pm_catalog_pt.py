"""The Portuguese texts of the monthly report (issue #84), with the same keys and placeholders as the English ones."""

from __future__ import annotations

CATALOG = {
    "label_descriptive": "descritivo, sem grupo de controle",
    "label_line": "Este relatório é **descritivo, sem grupo de controle**.",
    "mark_small_n": "N < 20: só descritivo",
    "mark_axes_n": "eixos com N diferente",
    "mark_gp1": "G-P1: M4 caiu e M1 subiu desde o mês anterior",
    "mark_incomplete": "incompleta: G-P5 abaixo de 90%",
    "not_tracked": "n/a (não rastreado)",
    "title": "Relatório de métricas de processo: {month} (interno)",
    "line_period": "Mês {month} (UTC), dados até {as_of}.",
    "line_in_progress": "**Mês em andamento (`in_progress`):** os números ainda vão mudar.",
    "line_immature": "**M1 fica imaturo até {date}:** ainda podem aparecer defeitos que escaparam.",
    "line_cohort": "Issues no mês: N = {n}.",
    "line_seed": "Intervalos: bootstrap percentil de 95% sobre as issues, semente {seed}, B = {resamples}.",
    "line_gp5": "G-P5, linhas de registro válidas: {share} ({valid} de {lines}; N = {n}).",
    "line_gp5_incomplete": (
        "G-P5, linhas de registro válidas: {share} ({valid} de {lines}; N = {n}). **Abaixo de 90%: as "
        "métricas declaradas do mês estão incompletas.**"
    ),
    "note_unit": (
        "A unidade é a issue, no mês (UTC) da primeira entrada em To Homologation, com todo o seu trabalho, "
        "sejam quais forem as datas. Invocações e achados nunca são o N."
    ),
    "note_not_measured": (
        "Não são medidos: o agente principal e o Codex. Um valor vazio ou desconhecido é `n/a`; um zero "
        "verdadeiro é `0`."
    ),
    "note_statistics": (
        "Quartis exigem N >= 4 e intervalos N >= 5; abaixo de N = 20 o intervalo cobre menos do que diz e é "
        "grosseiro para uma mediana, e [v; v] não é certeza. Os intervalos não são ajustados para várias "
        "linhas, e a sobreposição deles não é um teste."
    ),
    "note_series": (
        "Série: modelo · ferramenta · toolkit · tabela de preços · teto de ociosidade (s). Séries diferentes "
        "nunca são agregadas. Um componente com + mistura valores: extrair de novo com uma só versão de "
        "preços e um só teto resolve isso apenas enquanto os transcripts existirem. Achados e tempos de "
        "entrega não dependem de preços nem do teto, por isso mostram `n/a` ali."
    ),
    "note_toolkit": (
        "`unknown` em uma série é a versão do toolkit: `toolkit_sha` ainda não é registrado, então uma "
        "mudança do toolkit não quebra a série."
    ),
    "note_usd": "Os custos estão em USD equivalente de API, não no que uma assinatura cobra.",
    "heading_efficiencies": "Eficiências",
    "heading_effort": "Esforço por papel",
    "heading_planning": "Custo do planejamento",
    "heading_quality": "Qualidade",
    "heading_flow": "Fluxo",
    "heading_trend": "Tendência",
    "heading_coverage": "Cobertura e exclusões",
    "heading_limitations": "Limitações",
    "col_series": "Série",
    "col_n": "N",
    "col_mark": "Marca",
    "col_role": "Papel",
    "col_median": "Mediana [95%]",
    "col_quartiles": "P25–P75",
    "col_counter": "Contador",
    "col_count": "Contagem",
    "col_axis": "Eixo",
    "col_month": "Mês",
    "col_project": "Projeto",
    "col_issue": "Issue",
    "col_status": "Situação",
    "col_amount": "Quantidade",
    "col_sum": "Soma",
    "col_share": "Participação [95%]",
    "col_time": "Tempo",
    "col_cost": "Custo",
    "col_tokens": "Tokens",
    "col_n_active_min": "Minutos: N",
    "col_share_active_min": "Minutos: participação [95%]",
    "col_n_cost_usd_eq": "USD equivalente de API: N",
    "col_share_cost_usd_eq": "USD equivalente de API: participação [95%]",
    "col_n_tokens_total": "Tokens totais: N",
    "col_share_tokens_total": "Tokens totais: participação [95%]",
    "col_planning_median": "Planejamento: mediana [95%]",
    "col_planning_quartiles": "Planejamento: P25–P75",
    "col_planning_share": "Participação na issue: mediana [95%]",
    "col_planning_share_quartiles": "Participação na issue: P25–P75",
    "col_planning_month": "Participação no mês [95%]",
    "col_n_m4": "N (M4)",
    "col_m4": "M4: bugs encontrados em teste por issue [95%]",
    "col_m4b": "M4b: issues com bug [95%]",
    "col_recurrences": "Recorrências",
    "col_n_m1": "N (M1)",
    "col_m1": "M1: defeitos que escaparam por issue [95%]",
    "col_gp3": "G-P3: verificações bloqueadas por issue [95%]",
    "col_gp3_share": "G-P3: parcela bloqueada das verificações [95%]",
    "col_class": "Tipo do bug",
    "col_root_causes": "Causas raiz",
    "col_origin": "Origem",
    "col_m6": "M6: aplicadas por issue [95%]",
    "col_m6_raised": "M6: levantadas por issue [95%]",
    "col_applied": "Aplicadas",
    "col_wrong": "Rejeição por erro",
    "col_decided": "Com decisão",
    "col_undecided": "`undecided`",
    "col_m6b": "M6b: aplicadas das decididas [95%]",
    "col_gp4": "G-P4: rejeição por erro, do total com decisão [95%]",
    "col_m7_critical": "M7 crítica [95%]",
    "col_m7_high": "M7 alta [95%]",
    "col_m7_medium": "M7 média [95%]",
    "col_m7_low": "M7 baixa [95%]",
    "col_m7_total": "M7 todas as severidades [95%]",
    "col_m9": "M9: retornos por issue [95%]",
    "col_m9_median": "M9: mediana [95%]",
    "col_m9_share": "M9: issues com retrabalho [95%]",
    "col_time_n": "Tempo: N",
    "col_time_median": "Tempo: mediana [95%]",
    "col_time_quartiles": "Tempo: P25–P75",
    "col_time_geometric": "Tempo: média geométrica",
    "col_time_within": "Tempo: em [0.5; 2]",
    "col_cost_n": "Custo: N",
    "col_cost_median": "Custo: mediana [95%]",
    "col_cost_quartiles": "Custo: P25–P75",
    "col_cost_geometric": "Custo: média geométrica",
    "col_cost_within": "Custo: em [0.5; 2]",
    "col_tokens_n": "Tokens: N",
    "col_tokens_median": "Tokens: mediana [95%]",
    "col_tokens_quartiles": "Tokens: P25–P75",
    "col_tokens_geometric": "Tokens: média geométrica",
    "col_tokens_within": "Tokens: em [0.5; 2]",
    "amount_active_min": "Minutos ativos",
    "amount_cost_usd_eq": "USD equivalente de API",
    "amount_tokens_total": "Tokens totais",
    "amount_tokens_input": "Tokens de entrada",
    "amount_tokens_output": "Tokens de saída",
    "amount_tokens_cache_creation": "Tokens de criação de cache",
    "amount_tokens_cache_read": "Tokens de leitura de cache",
    "amount_invocations_transcript": "Invocações medidas",
    "scope_all": "todos os papéis",
    "scope_specialized": "revisores especializados",
    "scope_reviewer_origin": "reviewer e dev-reviewer",
    "table_eff_issue": "Eficiência por issue: realizado sobre estimado, 1 = como estimado",
    "table_eff_role": "Eficiência por papel: realizado sobre estimado, 1 = como estimado",
    "table_eff_by_main": "Dev pelo agente principal (tempo declarado), fora das linhas acima",
    "table_eff_funnel": "População das eficiências: cada issue do mês uma vez",
    "table_eff_exclusions": "Dentro das issues elegíveis, e papéis de um lado só",
    "table_eff_issues": "Issues do mês",
    "table_rework": "Retrabalho: parcela do realizado depois do ciclo 1, das issues com eficiência",
    "table_effort_shares": "Participação no esforço medido, das issues medidas por completo",
    "table_effort_amounts": "Esforço por papel e issue, das issues medidas por completo",
    "table_gp2": "G-P2: USD equivalente de API por issue",
    "table_effort_counters": "Issues medidas por completo, ou o primeiro motivo para não",
    "table_planning": "Custo da etapa de estimativa, e sua parcela de estimativa mais execução",
    "table_planning_counters": "Issues planejadas cuja etapa de estimativa foi medida",
    "table_escapes": "M1 e M4",
    "table_escapes_immature": "M1 e M4, imaturo até {date}",
    "table_escape_counters": "População de M1 e M4, e defeitos fora de M1",
    "table_gp3": "G-P3: verificações que não puderam rodar, do QA e de todos os papéis",
    "table_m5": "M5: causas raiz dos bugs de teste por tipo",
    "table_m6": "M6: melhorias por issue revisada",
    "table_m6b": "M6b: melhorias aplicadas, entre as decididas",
    "table_m7": (
        "M7: defeitos levantados por revisores, por issue revisada; N são todas as issues revisadas, em cada "
        "linha"
    ),
    "table_gp4": "G-P4: achados de revisores rejeitados por estarem errados, entre os decididos",
    "table_finding_counters": "Achados a ler com cuidado: fora de M6b e G-P4, e possivelmente dentro de M6 e M7",
    "table_m9": "M9: retornos a Doing com ciclo publicado",
    "table_record_counters": "Registros",
    "table_lead": "Tempo de entrega (horas): de Doing à primeira entrada em To Homologation",
    "table_approval": (
        "Espera por aprovação (minutos), um limite inferior: aprovações manuais de ferramentas dentro de "
        "subagentes"
    ),
    "table_outside": "Fora de subagentes (horas): tempo humano, fila e agente principal, sem distinção",
    "table_flow_counters": "Issues com tempo de entrega, ou por que não",
    "table_trend_eff": "Medianas das eficiências por mês, bloco {block}",
    "table_trend_escapes": "M1 e M4 dos meses maduros, bloco {block}",
    "table_cohort": "Todas as issues dos arquivos, pelo primeiro motivo que se aplica",
    "table_measurement": "Issues e invocações do mês",
    "table_links": "Invocações medidas dos arquivos, por vínculo",
    "line_effort_by_main": (
        "Trabalho de Dev pelo agente principal: {minutes} minutos declarados (N = {issues}), nunca somados "
        "às tabelas."
    ),
    "note_eff_cost_bias": (
        "`eff_cost` pode ter viés para cima: as leituras de cache estão no custo realizado e talvez não na "
        "estimativa."
    ),
    "note_eff_local_order": (
        "Um bloco de planejamento local não tem horário confiável, então não dá para verificar se veio antes "
        "de Doing: `order_not_checkable`."
    ),
    "note_effort": (
        "Parcela do esforço medido dos subagentes: o agente principal e o Codex não são medidos. Minutos são "
        "esforço, e papéis em paralelo se sobrepõem."
    ),
    "note_planning": (
        "Planejamento são apenas as execuções de estimativa. Rodadas repetidas contam, e a estimativa do "
        "agente principal não tem transcript."
    ),
    "note_m1": (
        "M1 conta defeitos rotulados e abertos até 30 dias depois da primeira entrada em To Homologation, no "
        "mês da issue de onde escaparam; zero quer dizer que nenhum foi rotulado. Um defeito sem origem "
        "conhecida conta aqui no mês em que foi aberto. Pular o QA reduz M4: veja `without_qa`."
    ),
    "note_trend": (
        "Meses até o deste relatório, com pelo menos uma issue. Cada bloco é uma série sem outra no meio; "
        "blocos não se ligam. M1 e M4 aparecem só nos meses maduros."
    ),
    "note_no_control": "Sem grupo de controle: nada aqui diz que o toolkit causa um resultado.",
    "note_declared": "Achados, vereditos e verificações são declarados pelos mesmos agentes que fizeram o trabalho.",
    "note_selection": "Quem opera o instrumento escolhe quais issues o usam e quais são ignoradas.",
    "note_labelling": "Os defeitos que escaparam são rotulados à mão, então M1 é tão completo quanto os rótulos.",
    "note_skipped": "As issues ignoradas (`skip_issues`) não têm linha nos arquivos e são invisíveis aqui.",
    "note_people": (
        "Este relatório não se destina a avaliar pessoas e não é válido para isso. Com uma só pessoa "
        "desenvolvendo, a espera por aprovação e o tempo de entrega são sobre ela."
    ),
    "note_pseudonymous": "Apelidos e números das issues são pseudônimos, não anônimos.",
    "line_internal": "**Interno: não publique nem compartilhe.** Ainda não há modo público.",
}
