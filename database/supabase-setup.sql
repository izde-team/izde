-- =====================================================================
-- IZDE: общая база в Supabase. Вставьте ВЕСЬ этот текст в SQL Editor и нажмите Run.
-- =====================================================================

-- 1. Находки
create table if not exists public.items (
  id text primary key,
  img text not null,             -- фото (сжатое, в виде data-URL)
  loc text, ts bigint, note text,
  src text,                      -- user | device
  dev text,                      -- id камеры
  status text not null default 'detected',
  cat text, descr text,
  created bigint not null,
  by_email text,                 -- почта нашедшего или role:guard (камера)
  by_name text,
  sample boolean default false
);

-- 2. Переписка владельца и нашедшего
create table if not exists public.messages (
  id text primary key,
  item text not null,
  asker text not null,           -- почта владельца
  finder text not null,          -- почта нашедшего или role:guard
  sender text not null,
  body text not null check (char_length(body) <= 500),
  ts bigint not null
);

-- 3. Заявки «Я потерял» (видит только автор)
create table if not exists public.requests (
  id text primary key,
  by_email text not null,
  text text, loc text, ts bigint,
  created bigint not null,
  closed boolean default false
);

-- Кто охрана: роль хранится в аккаунте при регистрации
create or replace function public.izde_email() returns text language sql stable as $$ select coalesce(auth.jwt() ->> 'email', '') $$;
create or replace function public.izde_is_guard() returns boolean language sql stable as $$ select coalesce(auth.jwt() -> 'user_metadata' ->> 'role', '') = 'guard' $$;

alter table public.items    enable row level security;
alter table public.messages enable row level security;
alter table public.requests enable row level security;

drop policy if exists "items_read" on public.items;
drop policy if exists "items_add" on public.items;
drop policy if exists "items_edit" on public.items;
drop policy if exists "items_delete" on public.items;
create policy "items_read"   on public.items for select using (true);
create policy "items_add"    on public.items for insert to authenticated with check (by_email = izde_email() or (by_email = 'role:guard'));
create policy "items_edit"   on public.items for update to authenticated using (by_email = izde_email() or izde_is_guard());
create policy "items_delete" on public.items for delete to authenticated using (by_email = izde_email() or izde_is_guard());

drop policy if exists "msg_read" on public.messages;
drop policy if exists "msg_add" on public.messages;
create policy "msg_read" on public.messages for select to authenticated
  using (asker = izde_email() or finder = izde_email() or (finder = 'role:guard' and izde_is_guard()));
create policy "msg_add" on public.messages for insert to authenticated
  with check (sender = izde_email() and (asker = izde_email() or finder = izde_email() or (finder = 'role:guard' and izde_is_guard())));

drop policy if exists "req_own" on public.requests;
create policy "req_own" on public.requests for all to authenticated
  using (by_email = izde_email()) with check (by_email = izde_email());

-- Живое обновление: новые находки и сообщения приходят сразу на все устройства
do $$ begin
  begin alter publication supabase_realtime add table public.items;    exception when others then null; end;
  begin alter publication supabase_realtime add table public.messages; exception when others then null; end;
  begin alter publication supabase_realtime add table public.requests; exception when others then null; end;
end $$;

-- Примеры находок для демо (можно удалить кнопкой «Удалить примеры» в панели охраны)
insert into public.items (id, img, loc, ts, note, src, dev, status, cat, descr, created, by_email, by_name, sample) values
('sample-thermos', 'data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCA0MDAgMzAwIj48cmVjdCB3aWR0aD0iNDAwIiBoZWlnaHQ9IjMwMCIgZmlsbD0iI2M5YjQ5YSIvPjxnIHN0cm9rZT0iI2JiYTQ4NyIgc3Ryb2tlLXdpZHRoPSIzIj48bGluZSB4MT0iMCIgeTE9IjAiIHgyPSIwIiB5Mj0iMzAwIi8+PGxpbmUgeDE9IjQwIiB5MT0iMCIgeDI9IjQwIiB5Mj0iMzAwIi8+PGxpbmUgeDE9IjgwIiB5MT0iMCIgeDI9IjgwIiB5Mj0iMzAwIi8+PGxpbmUgeDE9IjEyMCIgeTE9IjAiIHgyPSIxMjAiIHkyPSIzMDAiLz48bGluZSB4MT0iMTYwIiB5MT0iMCIgeDI9IjE2MCIgeTI9IjMwMCIvPjxsaW5lIHgxPSIyMDAiIHkxPSIwIiB4Mj0iMjAwIiB5Mj0iMzAwIi8+PGxpbmUgeDE9IjI0MCIgeTE9IjAiIHgyPSIyNDAiIHkyPSIzMDAiLz48bGluZSB4MT0iMjgwIiB5MT0iMCIgeDI9IjI4MCIgeTI9IjMwMCIvPjxsaW5lIHgxPSIzMjAiIHkxPSIwIiB4Mj0iMzIwIiB5Mj0iMzAwIi8+PGxpbmUgeDE9IjM2MCIgeTE9IjAiIHgyPSIzNjAiIHkyPSIzMDAiLz48L2c+PHJlY3QgeD0iMTcwIiB5PSI2MCIgd2lkdGg9IjcwIiBoZWlnaHQ9IjIwMCIgcng9IjE4IiBmaWxsPSIjMWY0ZmQxIi8+PHJlY3QgeD0iMTc4IiB5PSI0MCIgd2lkdGg9IjU0IiBoZWlnaHQ9IjMwIiByeD0iOCIgZmlsbD0iIzIwMjk0YSIvPjxyZWN0IHg9IjE4NSIgeT0iMTQwIiB3aWR0aD0iNDAiIGhlaWdodD0iMzAiIHJ4PSI2IiBmaWxsPSIjZjJjMjMwIi8+PC9zdmc+', 'аудитория 204', 1797301270880, '', 'device', 'room_204', 'detected', 'термос', 'Синий металлический термос с чёрной крышкой и жёлтой наклейкой.', 1797301270880, 'role:guard', 'Охрана / водитель', true),
('sample-backpack', 'data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCA0MDAgMzAwIj48cmVjdCB3aWR0aD0iNDAwIiBoZWlnaHQ9IjMwMCIgZmlsbD0iI2M5YjQ5YSIvPjxnIHN0cm9rZT0iI2JiYTQ4NyIgc3Ryb2tlLXdpZHRoPSIzIj48bGluZSB4MT0iMCIgeTE9IjAiIHgyPSIwIiB5Mj0iMzAwIi8+PGxpbmUgeDE9IjQwIiB5MT0iMCIgeDI9IjQwIiB5Mj0iMzAwIi8+PGxpbmUgeDE9IjgwIiB5MT0iMCIgeDI9IjgwIiB5Mj0iMzAwIi8+PGxpbmUgeDE9IjEyMCIgeTE9IjAiIHgyPSIxMjAiIHkyPSIzMDAiLz48bGluZSB4MT0iMTYwIiB5MT0iMCIgeDI9IjE2MCIgeTI9IjMwMCIvPjxsaW5lIHgxPSIyMDAiIHkxPSIwIiB4Mj0iMjAwIiB5Mj0iMzAwIi8+PGxpbmUgeDE9IjI0MCIgeTE9IjAiIHgyPSIyNDAiIHkyPSIzMDAiLz48bGluZSB4MT0iMjgwIiB5MT0iMCIgeDI9IjI4MCIgeTI9IjMwMCIvPjxsaW5lIHgxPSIzMjAiIHkxPSIwIiB4Mj0iMzIwIiB5Mj0iMzAwIi8+PGxpbmUgeDE9IjM2MCIgeTE9IjAiIHgyPSIzNjAiIHkyPSIzMDAiLz48L2c+PHJlY3QgeD0iMTMwIiB5PSI3MCIgd2lkdGg9IjE0MCIgaGVpZ2h0PSIxOTAiIHJ4PSI0MCIgZmlsbD0iIzFiMWIxZiIvPjxyZWN0IHg9IjE1NSIgeT0iMTcwIiB3aWR0aD0iOTAiIGhlaWdodD0iNzAiIHJ4PSIxNiIgZmlsbD0iIzJjMmMzMyIvPjxwYXRoIGQ9Ik0xNzAgNzAgUTIwMCAzMCAyMzAgNzAiIHN0cm9rZT0iIzFiMWIxZiIgc3Ryb2tlLXdpZHRoPSIxMiIgZmlsbD0ibm9uZSIvPjwvc3ZnPg==', 'маршрутка 110', 1797240070880, '', 'device', 'bus_110_03', 'detected', 'рюкзак', 'Чёрный тканевый рюкзак с передним карманом.', 1797240070880, 'role:guard', 'Охрана / водитель', true),
('sample-umbrella', 'data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCA0MDAgMzAwIj48cmVjdCB3aWR0aD0iNDAwIiBoZWlnaHQ9IjMwMCIgZmlsbD0iI2M5YjQ5YSIvPjxnIHN0cm9rZT0iI2JiYTQ4NyIgc3Ryb2tlLXdpZHRoPSIzIj48bGluZSB4MT0iMCIgeTE9IjAiIHgyPSIwIiB5Mj0iMzAwIi8+PGxpbmUgeDE9IjQwIiB5MT0iMCIgeDI9IjQwIiB5Mj0iMzAwIi8+PGxpbmUgeDE9IjgwIiB5MT0iMCIgeDI9IjgwIiB5Mj0iMzAwIi8+PGxpbmUgeDE9IjEyMCIgeTE9IjAiIHgyPSIxMjAiIHkyPSIzMDAiLz48bGluZSB4MT0iMTYwIiB5MT0iMCIgeDI9IjE2MCIgeTI9IjMwMCIvPjxsaW5lIHgxPSIyMDAiIHkxPSIwIiB4Mj0iMjAwIiB5Mj0iMzAwIi8+PGxpbmUgeDE9IjI0MCIgeTE9IjAiIHgyPSIyNDAiIHkyPSIzMDAiLz48bGluZSB4MT0iMjgwIiB5MT0iMCIgeDI9IjI4MCIgeTI9IjMwMCIvPjxsaW5lIHgxPSIzMjAiIHkxPSIwIiB4Mj0iMzIwIiB5Mj0iMzAwIi8+PGxpbmUgeDE9IjM2MCIgeTE9IjAiIHgyPSIzNjAiIHkyPSIzMDAiLz48L2c+PHBhdGggZD0iTTExMCAxNzAgUTIwMCA0MCAyOTAgMTcwIFoiIGZpbGw9IiNkNDJhMmEiLz48bGluZSB4MT0iMjAwIiB5MT0iMTcwIiB4Mj0iMjAwIiB5Mj0iMjUwIiBzdHJva2U9IiMzMzMiIHN0cm9rZS13aWR0aD0iNyIvPjxwYXRoIGQ9Ik0yMDAgMjUwIHEwIDIwIC0xOCAyMCIgc3Ryb2tlPSIjMzMzIiBzdHJva2Utd2lkdGg9IjciIGZpbGw9Im5vbmUiLz48L3N2Zz4=', 'аудитория 312', 1797204070880, '', 'user', '', 'stored', 'зонт', 'Красный складной зонт с тёмной ручкой.', 1797204070880, 'role:guard', 'Охрана / водитель', true),
('sample-phone', 'data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCA0MDAgMzAwIj48cmVjdCB3aWR0aD0iNDAwIiBoZWlnaHQ9IjMwMCIgZmlsbD0iI2M5YjQ5YSIvPjxnIHN0cm9rZT0iI2JiYTQ4NyIgc3Ryb2tlLXdpZHRoPSIzIj48bGluZSB4MT0iMCIgeTE9IjAiIHgyPSIwIiB5Mj0iMzAwIi8+PGxpbmUgeDE9IjQwIiB5MT0iMCIgeDI9IjQwIiB5Mj0iMzAwIi8+PGxpbmUgeDE9IjgwIiB5MT0iMCIgeDI9IjgwIiB5Mj0iMzAwIi8+PGxpbmUgeDE9IjEyMCIgeTE9IjAiIHgyPSIxMjAiIHkyPSIzMDAiLz48bGluZSB4MT0iMTYwIiB5MT0iMCIgeDI9IjE2MCIgeTI9IjMwMCIvPjxsaW5lIHgxPSIyMDAiIHkxPSIwIiB4Mj0iMjAwIiB5Mj0iMzAwIi8+PGxpbmUgeDE9IjI0MCIgeTE9IjAiIHgyPSIyNDAiIHkyPSIzMDAiLz48bGluZSB4MT0iMjgwIiB5MT0iMCIgeDI9IjI4MCIgeTI9IjMwMCIvPjxsaW5lIHgxPSIzMjAiIHkxPSIwIiB4Mj0iMzIwIiB5Mj0iMzAwIi8+PGxpbmUgeDE9IjM2MCIgeTE9IjAiIHgyPSIzNjAiIHkyPSIzMDAiLz48L2c+PHJlY3QgeD0iMTYwIiB5PSI2MCIgd2lkdGg9IjkwIiBoZWlnaHQ9IjE4MCIgcng9IjE2IiBmaWxsPSIjMmY5ZTViIi8+PHJlY3QgeD0iMTcwIiB5PSI3NiIgd2lkdGg9IjcwIiBoZWlnaHQ9IjE0MCIgcng9IjYiIGZpbGw9IiMxMTEiLz48L3N2Zz4=', 'маршрутка 245', 1797153670880, '', 'user', '', 'stored', 'телефон', 'Смартфон в зелёном силиконовом чехле.', 1797153670880, 'role:guard', 'Охрана / водитель', true)
on conflict (id) do nothing;
