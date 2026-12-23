-- Chaves estrangeiras: criadas depois da carga (contatos <-> liderancas se referenciam mutuamente).
alter table cadastro.contatos
    add constraint fk_contatos_lideranca foreign key (id_lideranca_vinculada)
    references cadastro.liderancas (id_lideranca) on update cascade on delete set null;

alter table cadastro.liderancas
    add constraint fk_liderancas_contato foreign key (id_contato_lideranca)
    references cadastro.contatos (id_contato) on update cascade on delete set null;

alter table atendimentos.atendimentos
    add constraint fk_atend_contato foreign key (id_contato)
    references cadastro.contatos (id_contato) on update cascade on delete restrict;

alter table atendimentos.atendimentos_tags
    add constraint fk_atend_tags_atendimento foreign key (id_atendimento)
    references atendimentos.atendimentos (id_atendimento) on update cascade on delete cascade;

alter table atendimentos.atendimentos_tags
    add constraint fk_atend_tags_tag foreign key (id_tag)
    references referencia.tags (id_tag) on update cascade on delete restrict;
