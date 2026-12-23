"""
ETAPA 11 - Agrupa as demandas do legado (datas próximas, 30 dias) e atualiza os títulos. Rodar DEPOIS da etapa 10.

Uso (na pasta do projeto):
  .venv\\Scripts\\python pipeline\\11_agrupar_demandas_titulos_nuvem.py            -> ENSAIO (rollback)
  .venv\\Scripts\\python pipeline\\11_agrupar_demandas_titulos_nuvem.py --aplicar  -> grava

Decisões do gabinete (25/11/2026): agrupar datas do mesmo registro até 30 dias da 1ª data em 1 atendimento;
nomes de tag novos (Kit colchão etc.) também nos títulos; só colunas que o site já usa.
  - demanda mantida = a do trecho mais antigo do grupo (o mesmo id que o atendimento agrupado manteve):
    tags = todas as do grupo; data-limite = última data do grupo depois do lançamento (senão prazo padrão 10);
    categoria e título recalculados; descrição = descrições dos trechos, em ordem; status: aberta se algum
    trecho estava aberto, senão concluída (conclusão = a mais recente)
  - demandas dos outros trechos do grupo: vão para a LIXEIRA do sistema (dt_exclusao), não são apagadas
  - título de todas as demandas do legado, pela regra da carga do dev:
      categoria Saúde -> "Atendimento de saúde"; senão as tags (sem a ação) em ordem alfabética, com " · ";
      só a ação -> nome da ação; sem tag -> "Atendimento do sistema legado"; com ação e detalhe -> " — <ação>"
  - atendimentos_tags: reaplica as tags dos atendimentos agrupados (regra nova da Defesa Civil)
"""
import argparse
import importlib.util
import os
import sys
import uuid

import duckdb
import pandas as pd
from google.cloud.sql.connector import Connector

AQUI = os.path.dirname(os.path.abspath(__file__))
def _mod(nome, arq):
    sp = importlib.util.spec_from_file_location(nome, os.path.join(AQUI, arq))
    m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m
carga = _mod("carga", "04_carregar_cloudsql.py")
e10 = _mod("e10", "10_corrigir_demandas_nuvem.py")
NL2 = chr(10) * 2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--projeto", default="projeto-homolog")
    ap.add_argument("--instancia", default="gabinete-pg")
    ap.add_argument("--aplicar", action="store_true")
    a = ap.parse_args()
    os.environ.pop("CURL_CA_BUNDLE", None)

    local = duckdb.connect(carga.DB_LOCAL, read_only=True)
    trechos = local.execute("""
        select s.id_atendimento, g.id_contato, s.ds_texto_atendimento as texto, s.dt_data_texto, s.dt_texto_corrigida,
               s.dt_abertura_atendimento as lancamento, ag.id_atendimento_grupo, ag.nr_ordem
        from main_intermediate.int_atendimentos__segmentos s
        join main_intermediate.int_contatos__grupos g using (id_registro)
        join main_intermediate.int_atendimentos__agrupados ag using (id_atendimento)""").df()
    tags_trecho = local.execute("select id_atendimento, nm_grupo_tag, nm_tag from main_intermediate.int_atendimentos__tags").df()
    tags_atend = local.execute("""select id_atendimento, nm_tag_cadastro, sum(qt_mencoes)::smallint, min(id_atendimento_tag)
                                  from main_atendimentos.atendimentos_tags group by 1, 2""").df()
    tags_atend.columns = ["id_atendimento", "nm_tag", "qt", "id_local"]

    senha = carga.gcloud("secrets", "versions", "access", "latest", f"--secret=cloudsql-{a.instancia}-postgres",
                         f"--project={a.projeto}")
    con = Connector()
    pg = con.connect(f"{a.projeto}:southamerica-east1:{a.instancia}", "pg8000", user="postgres", password=senha, db="gabinete")
    pg.autocommit = False
    cur = pg.cursor()

    def df(sql, cols, *p):
        cur.execute(sql, p)
        return pd.DataFrame(cur.fetchall(), columns=cols)

    try:
        cur.execute("select set_config('app.usuario', 'carga.legado', true)")
        cur.execute("select pg_advisory_xact_lock(hashtextextended('gabinete.carga_legado', 0))")
        cur.execute("set local lock_timeout = '10s'")

        dem = df("""select d.id_demanda, d.id_contato, dd.ds_descricao, (d.dt_criacao at time zone 'America/Sao_Paulo')::date,
                           d.cd_status, d.dt_conclusao, d.ds_titulo, d.id_categoria, d.dt_exclusao
                    from demandas.demandas d join demandas.demandas_detalhes dd using (id_demanda)
                    where d.cd_origem = 'legado'""",
                 ["id_demanda", "id_contato", "descricao", "abertura", "status", "conclusao", "titulo", "id_categoria", "exclusao"])
        cat = df("select id_categoria, nm_categoria from demandas.categorias", ["id_categoria", "nm_categoria"])
        id_cat, nm_cat = dict(zip(cat.nm_categoria, cat.id_categoria)), dict(zip(cat.id_categoria, cat.nm_categoria))
        ref = df("select id_tag, nm_grupo_tag, nm_tag from referencia.tags", ["id_tag", "nm_grupo_tag", "nm_tag"])
        id_tag, grupo_tag = dict(zip(ref.nm_tag, ref.id_tag)), dict(zip(ref.nm_tag, ref.nm_grupo_tag))
        atuais = df("""select x.id_demanda, x.id_tag_universal from demandas.demandas_tags_universais x
                       join demandas.demandas d using (id_demanda) where d.cd_origem = 'legado'""", ["id_demanda", "id_tu"])
        if dem.exclusao.notna().any():
            sys.exit("PARADO: já há demanda do legado na lixeira; conferir antes de agrupar.")

        # ---- ligação demanda -> trecho (mesma da etapa 10; depois da etapa 10 a abertura = lançamento)
        norm = lambda s: s.fillna("").str.split(NL2).str[0].str.strip()
        dem["k"] = dem.id_contato + "|" + norm(dem.descricao)
        trechos["k"] = trechos.id_contato + "|" + norm(trechos.texto)
        dem["n"] = dem.sort_values(["abertura", "id_demanda"]).groupby("k").cumcount()
        trechos["n"] = trechos.sort_values(["lancamento", "dt_data_texto", "id_atendimento"]).groupby("k").cumcount()
        m = dem.merge(trechos.drop(columns=["id_contato"]), on=["k", "n"], how="left")
        if m.id_atendimento.isna().any() or m.id_atendimento.duplicated().any() or len(m) != len(trechos):
            sys.exit(f"PARADO: ligação demanda->trecho não é 1:1 (sem par {m.id_atendimento.isna().sum()}).")

        # ---- tags e ação por trecho (ação vira grupo; só fica como tag se o trecho não tiver outro serviço)
        tt = tags_trecho.copy()
        prio = {t: i for i, t in enumerate(e10.PRIORIDADE_ACAO)}
        acao_trecho, det_trecho = {}, {}
        for idt, g in tt.groupby("id_atendimento"):
            ev = g[g.nm_grupo_tag == "Evento / Ação"].nm_tag.tolist()
            acao_trecho[idt] = min(ev, key=lambda t: prio.get(t, 99)) if ev else None
            det_trecho[idt] = sorted(set(g[g.nm_grupo_tag != "Evento / Ação"].nm_tag))

        # categoria: a mesma função da etapa 10 (aprendida da carga do dev)
        tu_para_tag = {f"legado-tag-{i}": n for n, i in id_tag.items()}
        atuais["nm_tag"] = atuais.id_tu.map(tu_para_tag)
        base = atuais.merge(dem[["id_demanda", "id_categoria"]], on="id_demanda").merge(cat, on="id_categoria")
        so_uma = base.groupby("id_demanda").filter(lambda g: len(g) == 1)
        cat_por_tag = {t: g.nm_categoria.mode().iloc[0] for t, g in so_uma.groupby("nm_tag")
                       if grupo_tag.get(t) in ("Pet", "Documentação")}

        def categoria(tags):
            cands = []
            for t in tags:
                gr = grupo_tag[t]
                if gr.startswith("Saúde"):
                    cands.append("Saúde")
                elif gr in ("Pet", "Documentação"):
                    cands.append(cat_por_tag.get(t, "Saúde PET" if gr == "Pet" else "Emissão de RG"))
                else:
                    cands.append(e10.CATEGORIA_GRUPO.get(gr, e10.SEM_TAG))
            return min(cands, key=e10.ORDEM_CATEGORIA.index) if cands else e10.SEM_TAG

        def titulo(nm_categoria, detalhes, acao):
            if nm_categoria == "Saúde":
                base_t = "Atendimento de saúde"
            elif detalhes:
                base_t = " · ".join(sorted(detalhes))
            elif acao:
                return acao
            else:
                return "Atendimento do sistema legado"
            return f"{base_t} — {acao}" if acao else base_t

        # ---- monta cada demanda final (grupo) a partir dos trechos
        m = m.sort_values(["id_atendimento_grupo", "nr_ordem"])
        finais, lixeira = [], []
        for gid, g in m.groupby("id_atendimento_grupo", sort=False):
            mantida = g[g.id_atendimento == gid].iloc[0]
            outras = g[g.id_atendimento != gid]
            lixeira += outras.id_demanda.tolist()
            detalhes = sorted({t for i in g.id_atendimento for t in det_trecho.get(i, [])})
            acoes = [acao_trecho.get(i) for i in g.id_atendimento if acao_trecho.get(i)]
            acao = min(acoes, key=lambda t: prio.get(t, 99)) if acoes else None
            tags = detalhes if detalhes else ([acao] if acao else [])
            nmc = categoria(tags)
            lanc = pd.Timestamp(mantida.lancamento)
            ult = pd.to_datetime(g.dt_texto_corrigida).max()
            prazo = int((ult - lanc).days) if pd.notna(ult) and ult > lanc else 10
            abertos = g[g.status != "concluida"]
            status = abertos.status.iloc[0] if len(abertos) else "concluida"
            conclusao = None if len(abertos) else g.conclusao.max()
            descr = NL2.join(g.descricao.fillna("")) if len(outras) else mantida.descricao
            finais.append((mantida.id_demanda, mantida.id_contato, lanc.date(), prazo, id_cat[nmc],
                           titulo(nmc, detalhes, acao), status, conclusao, descr, len(outras) > 0, tags))
        fin = pd.DataFrame(finais, columns=["id_demanda", "id_contato", "dia", "prazo", "id_categoria", "titulo", "status",
                                            "conclusao", "descricao", "agrupada", "tags"])

        # ---- grava demandas mantidas
        cur.execute("""create temp table tmp_fin (id_demanda varchar, dia date, prazo smallint, id_categoria varchar,
                       titulo varchar, status varchar, conclusao timestamptz, descricao text, agrupada boolean) on commit drop""")
        cur.execute("copy tmp_fin from stdin with (format csv, null '\\N')",
                    stream=carga.csv_de(fin[["id_demanda", "dia", "prazo", "id_categoria", "titulo", "status", "conclusao",
                                             "descricao", "agrupada"]].astype(object).where(fin.notna(), None).itertuples(index=False)))
        cur.execute("""update demandas.demandas d set
                         qt_prazo_dias = t.prazo, id_categoria = t.id_categoria, ds_titulo = t.titulo,
                         cd_status = t.status, dt_conclusao = t.conclusao
                       from tmp_fin t
                       where d.id_demanda = t.id_demanda and d.cd_origem = 'legado'
                         and (d.qt_prazo_dias, d.id_categoria, d.ds_titulo, d.cd_status, d.dt_conclusao)
                             is distinct from (t.prazo, t.id_categoria, t.titulo, t.status, t.conclusao)""")
        dem_atualizadas = cur.rowcount
        cur.execute("""update demandas.demandas_detalhes dd set ds_descricao = t.descricao
                       from tmp_fin t where dd.id_demanda = t.id_demanda and t.agrupada and dd.cd_origem = 'legado'
                         and dd.ds_descricao is distinct from t.descricao""")
        descr_atualizadas = cur.rowcount

        # ---- tags das demandas mantidas = tags do grupo
        quer = pd.DataFrame([(r.id_demanda, r.id_contato, f"legado-tag-{id_tag[t]}") for r in fin.itertuples() for t in r.tags],
                            columns=["id_demanda", "id_contato", "id_tu"])
        cur.execute("create temp table tmp_tg (id_demanda varchar, id_contato varchar, id_tu varchar) on commit drop")
        cur.execute("copy tmp_tg from stdin with (format csv, null '\\N')", stream=carga.csv_de(quer.itertuples(index=False)))
        cur.execute("""delete from demandas.demandas_tags_universais x
                       where x.cd_origem = 'legado' and x.id_demanda in (select id_demanda from tmp_fin)
                         and not exists (select 1 from tmp_tg t where t.id_demanda = x.id_demanda and t.id_tu = x.id_tag_universal)""")
        tags_rem = cur.rowcount
        faltam = df("""select t.id_demanda, t.id_contato, t.id_tu from tmp_tg t where not exists
                         (select 1 from demandas.demandas_tags_universais x where x.id_demanda = t.id_demanda and x.id_tag_universal = t.id_tu)""",
                    ["id_demanda", "id_contato", "id_tu"])
        faltam.insert(0, "id", [str(uuid.uuid4()) for _ in range(len(faltam))])
        cur.execute("create temp table tmp_ins (id varchar, id_demanda varchar, id_contato varchar, id_tu varchar) on commit drop")
        cur.execute("copy tmp_ins from stdin with (format csv, null '\\N')", stream=carga.csv_de(faltam.itertuples(index=False)))
        cur.execute("""insert into demandas.demandas_tags_universais (id_demanda_tag, id_demanda, id_contato, id_tag_universal, cd_origem, dt_criacao)
                       select t.id, t.id_demanda, t.id_contato, t.id_tu, 'legado', d.dt_criacao from tmp_ins t join demandas.demandas d using (id_demanda)""")
        tags_ins = cur.rowcount

        # ---- demandas absorvidas: lixeira do sistema (escondidas, recuperáveis)
        cur.execute("""update demandas.demandas set dt_exclusao = now()
                       where cd_origem = 'legado' and dt_exclusao is null and id_demanda = any(%s)""", (lixeira,))
        na_lixeira = cur.rowcount

        # ---- tags dos atendimentos agrupados (tabela atendimentos_tags), chave (id_atendimento, id_tag)
        ta = tags_atend.assign(id_tag=tags_atend.nm_tag.map(id_tag))
        if ta.id_tag.isna().any():
            sys.exit("PARADO: tag de atendimento sem cadastro.")
        cur.execute("create temp table tmp_at (id_atendimento varchar, id_tag smallint, qt smallint, id_local varchar) on commit drop")
        cur.execute("copy tmp_at from stdin with (format csv, null '\\N')",
                    stream=carga.csv_de(ta[["id_atendimento", "id_tag", "qt", "id_local"]].astype(object).itertuples(index=False)))
        cur.execute("""delete from atendimentos.atendimentos_tags x where x.cd_origem = 'legado'
                         and not exists (select 1 from tmp_at t where t.id_atendimento = x.id_atendimento and t.id_tag = x.id_tag)""")
        at_rem = cur.rowcount
        cur.execute("""update atendimentos.atendimentos_tags x set qt_mencoes = t.qt from tmp_at t
                       where x.id_atendimento = t.id_atendimento and x.id_tag = t.id_tag and x.cd_origem = 'legado'
                         and x.qt_mencoes is distinct from t.qt""")
        at_upd = cur.rowcount
        cur.execute("""insert into atendimentos.atendimentos_tags (id_atendimento_tag, id_atendimento, id_tag, qt_mencoes, cd_origem)
                       select t.id_local, t.id_atendimento, t.id_tag, t.qt, 'legado' from tmp_at t
                       where exists (select 1 from atendimentos.atendimentos a where a.id_atendimento = t.id_atendimento)
                         and not exists (select 1 from atendimentos.atendimentos_tags x where x.id_atendimento = t.id_atendimento and x.id_tag = t.id_tag)""")
        at_ins = cur.rowcount

        # ---- conferências
        visiveis = df("select count(*) from demandas.demandas where cd_origem = 'legado' and dt_exclusao is null", ["n"]).n[0]
        n_atend = df("select count(*) from atendimentos.atendimentos where cd_origem = 'legado'", ["n"]).n[0]
        dif = df("""select count(*) filter (where d.qt_prazo_dias <> t.prazo or d.id_categoria <> t.id_categoria
                                            or d.ds_titulo <> t.titulo or d.cd_status <> t.status)
                    from demandas.demandas d join tmp_fin t using (id_demanda)""", ["n"]).n[0]
        tg_nuvem = df("select id_demanda, id_tag_universal from demandas.demandas_tags_universais where id_demanda in (select id_demanda from tmp_fin)",
                      ["id_demanda", "id_tu"])
        dif_tags = len(set(map(tuple, tg_nuvem.values)) ^ set(map(tuple, quer[["id_demanda", "id_tu"]].values)))
        at_nuvem = df("select count(*) from atendimentos.atendimentos_tags where cd_origem = 'legado'", ["n"]).n[0]
        sistema = df("select count(*) from demandas.demandas where cd_origem = 'sistema' and dt_exclusao is null", ["n"]).n[0]

        print(f"\n{'APLICANDO' if a.aplicar else 'ENSAIO (nada fica gravado)'} em {a.projeto}")
        print(f"  demandas do legado visíveis: {visiveis} (atendimentos agrupados: {n_atend}) | na lixeira agora: {na_lixeira}")
        print(f"  demandas atualizadas: {dem_atualizadas} | descrições juntadas: {descr_atualizadas} | títulos que mudaram: "
              f"{(fin.set_index('id_demanda').titulo != dem.set_index('id_demanda').titulo.reindex(fin.id_demanda)).sum()}")
        print(f"  tags das demandas: removidas {tags_rem} | inseridas {tags_ins}")
        print(f"  tags dos atendimentos: removidas {at_rem} | atualizadas {at_upd} | inseridas {at_ins} | total {at_nuvem} (local {len(ta)})")
        print(f"  demandas do sistema visíveis (não tocadas): {sistema}")
        ex = fin.merge(m[["id_demanda", "id_atendimento"]], on="id_demanda")
        for idr in ("A000000000001",):
            r = ex[ex.id_atendimento == idr]
            if len(r):
                r = r.iloc[0]; print(f"  exemplo: {r.titulo} | {nm_cat[r.id_categoria]} | prazo {r.prazo} | tags {r.tags}")
        print("  amostra de títulos:", fin.titulo.value_counts().head(12).to_dict())
        ok = visiveis == n_atend and dif == 0 and dif_tags == 0 and at_nuvem == len(ta)
        print(f"  conferência: demandas = atendimentos {visiveis == n_atend} | valores {dif == 0} | tags {dif_tags == 0} | "
              f"tags atend. {at_nuvem == len(ta)} -> {'OK' if ok else 'DIVERGE'}")
        if not ok:
            raise RuntimeError("conferência divergente")
        if a.aplicar:
            pg.commit(); print("  GRAVADO.")
        else:
            pg.rollback(); print("  desfeito (ensaio). Para gravar: --aplicar")
    except BaseException:
        pg.rollback()
        print("  nada foi gravado (rollback).")
        raise
    finally:
        pg.close(); con.close()


if __name__ == "__main__":
    main()
