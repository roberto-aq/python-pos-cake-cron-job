-- Eventos de Servientrega ya procesados por el bot.
-- Sirve para no repetir acciones y para detectar nuevas salidas a distribución.
create table public.eventos_procesados (
  guia          text        not null,
  tipo          text        not null check (tipo in ('agencia', 'distribucion', 'entregado')),
  fecha_evento  timestamptz not null,               -- fecha del evento según Servientrega
  order_id      text        not null,
  procesado_en  timestamptz not null default now(),
  primary key (guia, tipo, fecha_evento)
);

create index eventos_procesados_order_id_idx on public.eventos_procesados (order_id);

-- Solo el backend (secret key / service_role) accede a esta tabla.
alter table public.eventos_procesados enable row level security;
revoke all on table public.eventos_procesados from anon, authenticated;
grant select, insert on table public.eventos_procesados to service_role;
