-- Route jobs by model name instead of requiring one build digest per name.
select pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended('oshepherd_release_v1',0));
create or replace function oshepherd_api.submit_job(p_request jsonb)
returns jsonb language plpgsql security definer set search_path = pg_catalog as $$
declare caller oshepherd.api_keys; cluster oshepherd.clusters; job oshepherd.jobs;
  limits jsonb; fingerprint bytea; model_name text; digest text; worker_count integer; token uuid;
  queue_ms integer; total_ms integer; max_bytes integer; now_at timestamptz := pg_catalog.clock_timestamp();
begin
  perform oshepherd.check_wire(p_request, array['cluster_id','key','request','mode','limits','idempotency_key','consumer_token'], array['idempotency_key','consumer_token']);
  caller := oshepherd.caller(p_request);
  select * into cluster from oshepherd.clusters where id = caller.cluster_id;
  perform oshepherd.check_fields(p_request->'request', array['type','payload']);
  if p_request->>'mode' not in ('sync','async') or p_request #>> '{request,type}' not in ('generate','chat','embeddings','systemone')
    or pg_catalog.jsonb_typeof(p_request #> '{request,payload}') is distinct from 'object'
    or pg_catalog.jsonb_typeof(p_request #> '{request,payload,model}') is distinct from 'string'
    or pg_catalog.length(p_request #>> '{request,payload,model}') not between 1 and 256 then
    raise sqlstate 'PT422' using message = 'invalid_request';
  end if;
  if p_request #> '{request,payload,stream}' is not null and p_request #> '{request,payload,stream}' <> 'null'::jsonb
    and pg_catalog.jsonb_typeof(p_request #> '{request,payload,stream}') <> 'boolean' then
    raise sqlstate 'PT422' using message = 'invalid_request';
  end if;
  if p_request->>'mode' = 'async' and p_request #>> '{request,type}' in ('generate','chat') and p_request #> '{request,payload,stream}' = 'true'::jsonb then
    raise sqlstate 'PT422' using message = 'async_streaming_unsupported';
  end if;
  if pg_catalog.jsonb_typeof(p_request->'limits') is distinct from 'object' or exists(
    select 1 from pg_catalog.jsonb_object_keys(p_request->'limits') n where n not in ('queue_ms','total_ms','max_output_bytes')) then
    raise sqlstate 'PT422' using message = 'invalid_request';
  end if;
  limits := pg_catalog.jsonb_build_object('queue_ms', case when p_request->>'mode' = 'async' then 60000 else 30000 end,
    'total_ms', case when p_request->>'mode' = 'async' then 3600000 else 135000 end, 'max_output_bytes', 33554432) || (p_request->'limits');
  queue_ms := oshepherd.integer_field(limits, 'queue_ms', 1, 3600000);
  total_ms := oshepherd.integer_field(limits, 'total_ms', 1, case when p_request->>'mode' = 'async' then 86400000 else 135000 end);
  max_bytes := oshepherd.integer_field(limits, 'max_output_bytes', 1, 33554432);
  fingerprint := extensions.digest(pg_catalog.convert_to(pg_catalog.jsonb_build_object('request',p_request->'request','mode',p_request->'mode','limits',limits)::text,'UTF8'),'sha256');
  if p_request->'idempotency_key' <> 'null'::jsonb and (pg_catalog.jsonb_typeof(p_request->'idempotency_key') <> 'string'
    or pg_catalog.length(p_request->>'idempotency_key') not between 1 and 128) then
    raise sqlstate 'PT422' using message = 'invalid_request';
  end if;
  if p_request->'consumer_token' <> 'null'::jsonb then token := oshepherd.uuid_field(p_request,'consumer_token'); end if;
  if (p_request->>'mode' = 'sync') <> (token is not null) then raise sqlstate 'PT422' using message = 'invalid_request'; end if;
  select * into job from oshepherd.jobs where key_id = caller.id and
    (submit_operation = oshepherd.uuid_field(p_request,'operation_id') or idempotency_key = p_request->>'idempotency_key');
  if found then
    if job.request_hash <> fingerprint then raise sqlstate 'PT409' using message = 'idempotency_conflict'; end if;
    -- Consumer identity is never disclosed or replaced by an idempotency replay.
    if job.mode = 'sync' and job.consumer_token is distinct from token then raise sqlstate 'PT409' using message = 'consumer_conflict'; end if;
    return oshepherd.answer(oshepherd.job_wire(job));
  end if;
  perform oshepherd.reap(cluster.id, 128);
  if (select count(*) from oshepherd.jobs where cluster_id = cluster.id and state in ('queued','running')) >= cluster.max_active
    or (select count(*) from oshepherd.jobs where cluster_id = cluster.id and state = 'queued') >= cluster.max_queued
    or (select count(*) from oshepherd.jobs where key_id = caller.id and state in ('queued','running')) >= cluster.caller_max_active then
    raise sqlstate 'PT429' using message = 'capacity_exceeded';
  end if;
  model_name := p_request #>> '{request,payload,model}';
  if pg_catalog.strpos(model_name, ':') = 0 then model_name := model_name || ':latest'; end if;
  -- Route by model name: a tag can be a different build per platform. The
  -- recorded digest is informational and never restricts which worker claims.
  select count(*), min(m.digest) into worker_count, digest from oshepherd.worker_models m
    join oshepherd.workers w on w.id = m.worker_id where w.cluster_id = cluster.id and w.revoked_at is null
      and not w.draining and w.heartbeat_at > now_at - interval '60 seconds' and m.observed_at > now_at - interval '60 seconds'
      and m.name = model_name and m.operations ? (p_request #>> '{request,type}');
  if worker_count = 0 then raise sqlstate 'PT503' using message = 'model_unavailable'; end if;
  insert into oshepherd.jobs(cluster_id, key_id, submit_operation, idempotency_key, request_hash, request,
    mode, model_name, model_digest, stream, queue_budget_ms, queue_deadline, execution_deadline, consumer_token, consumer_until, max_output_bytes)
    values(cluster.id, caller.id, oshepherd.uuid_field(p_request,'operation_id'), p_request->>'idempotency_key', fingerprint,
      p_request->'request', p_request->>'mode', model_name, digest, (p_request #>> '{request,type}' in ('generate','chat')) and coalesce(p_request #> '{request,payload,stream}' = 'true'::jsonb,false),
      queue_ms, now_at + pg_catalog.make_interval(secs => least(queue_ms,total_ms)/1000.0), now_at + pg_catalog.make_interval(secs => total_ms/1000.0),
      token, case when token is not null then now_at + interval '60 seconds' end, max_bytes) returning * into job;
  return oshepherd.answer(oshepherd.job_wire(job));
end $$;

create or replace function oshepherd_api.heartbeat_and_claim(p_request jsonb)
returns jsonb language plpgsql security definer set search_path = pg_catalog as $$
declare worker oshepherd.workers; job oshepherd.jobs; active jsonb; replay jsonb; candidate jsonb; attempt uuid;
  claims jsonb := '[]'; stopped jsonb := '[]'; maximum integer; slots integer; response_bytes integer; candidate_bytes integer;
  now_at timestamptz := pg_catalog.clock_timestamp();
begin
  perform oshepherd.check_wire(p_request,array['session_id','generation','active_attempts','max_jobs','draining']);
  worker := oshepherd.lock_worker(p_request);
  maximum := oshepherd.integer_field(p_request,'max_jobs',0,64);
  if pg_catalog.jsonb_typeof(p_request->'draining') is distinct from 'boolean'
    or pg_catalog.jsonb_typeof(p_request->'active_attempts') is distinct from 'array'
    or pg_catalog.jsonb_array_length(p_request->'active_attempts') > 64 then raise sqlstate 'PT422' using message = 'invalid_request'; end if;
  perform oshepherd.reap(worker.cluster_id,128);
  update oshepherd.workers set heartbeat_at = now_at, draining = (p_request->>'draining')::boolean where id = worker.id;
  for active in select value from pg_catalog.jsonb_array_elements(p_request->'active_attempts') loop
    perform oshepherd.check_fields(active,array['job_id','attempt_id']);
    update oshepherd.jobs set lease_until = least(execution_deadline, now_at + interval '45 seconds')
      where id = oshepherd.uuid_field(active,'job_id') and attempt_id = oshepherd.uuid_field(active,'attempt_id')
      and worker_id = worker.id and generation = worker.generation and session_id = worker.session_id and state = 'running';
    if not found then stopped := stopped || pg_catalog.jsonb_build_array(active); end if;
  end loop;
  -- Replaying a lost claim response returns the assigned attempt without a
  -- second admission. Leases renew only for the caller's reported active set.
  replay := oshepherd.worker_replay(p_request,worker.id,'heartbeat_and_claim');
  if replay is not null then
    for active in select value from pg_catalog.jsonb_array_elements(replay #> '{data,jobs}') loop
      select * into job from oshepherd.jobs where id = (active->>'job_id')::uuid and attempt_id = (active->>'attempt_id')::uuid
        and state = 'running' and worker_id = worker.id and generation = worker.generation and session_id = worker.session_id;
      if not found then raise sqlstate 'PT409' using message = 'stale_attempt'; end if;
      claims := claims || pg_catalog.jsonb_build_array(active || pg_catalog.jsonb_build_object('request',job.request));
    end loop;
    return pg_catalog.jsonb_set(replay,'{data,jobs}',claims);
  end if;
  slots := least(maximum, worker.capacity - (select count(*) from oshepherd.jobs where worker_id = worker.id and state = 'running'),
    (select max_running from oshepherd.clusters where id = worker.cluster_id) -
      (select count(*) from oshepherd.jobs where cluster_id = worker.cluster_id and state = 'running'));
  if not (p_request->>'draining')::boolean and slots > 0 then
    -- RPC_RESPONSE_BYTES (Python/TypeScript): budget the complete jsonb wire
    -- envelope, including stop entries, before assigning any candidate job.
    response_bytes := pg_catalog.octet_length(oshepherd.answer(pg_catalog.jsonb_build_object(
      'jobs',claims,'stop',stopped,'server_now',oshepherd.timestamp_wire(now_at)))::text);
    for job in select j.* from oshepherd.jobs j where j.cluster_id = worker.cluster_id and j.state = 'queued' and j.available_at <= now_at
      and j.queue_deadline > now_at and j.execution_deadline > now_at and exists(select 1 from oshepherd.worker_models m
        where m.worker_id = worker.id and m.name = j.model_name
        and m.observed_at > now_at - interval '60 seconds' and m.operations ? (j.request->>'type'))
      order by j.created_at,j.id limit slots for update loop
      attempt := pg_catalog.gen_random_uuid();
      candidate := pg_catalog.jsonb_build_object('job_id',job.id,'attempt_id',attempt,
        'request',job.request,'mode',job.mode,'model_digest',job.model_digest,'execution_deadline',oshepherd.timestamp_wire(job.execution_deadline),
        'max_output_bytes',job.max_output_bytes);
      candidate_bytes := pg_catalog.octet_length(candidate::text) + case when claims = '[]'::jsonb then 0 else 2 end;
      if response_bytes + candidate_bytes > 2097152 then exit; end if;
      update oshepherd.jobs set state = 'running', worker_id = worker.id, generation = worker.generation, session_id = worker.session_id,
        attempt_id = attempt, attempts = attempts + 1, error = null,
        lease_until = least(execution_deadline,now_at + interval '45 seconds') where id = job.id returning * into job;
      claims := claims || pg_catalog.jsonb_build_array(candidate);
      response_bytes := response_bytes + candidate_bytes;
    end loop;
  end if;
  return oshepherd.worker_finish(p_request,worker.id,'heartbeat_and_claim',null,
    pg_catalog.jsonb_build_object('jobs',claims,'stop',stopped,'server_now',oshepherd.timestamp_wire(now_at)));
end $$;

create or replace function oshepherd_api.read_metadata(p_request jsonb)
returns jsonb language plpgsql security definer set search_path = pg_catalog as $$
declare caller oshepherd.api_keys; response jsonb; model_name text;
begin
  perform oshepherd.check_wire(p_request,array['cluster_id','key','operation','model'],array['model']); caller := oshepherd.caller(p_request);
  if p_request->>'operation' = 'tags' then
    select pg_catalog.jsonb_build_object('models',coalesce(pg_catalog.jsonb_agg(details order by name),'[]')) into response from (
      select distinct on (m.name) m.name,m.details from oshepherd.worker_models m join oshepherd.workers w on w.id = m.worker_id
        where w.cluster_id = caller.cluster_id and w.revoked_at is null and not w.draining and w.heartbeat_at > pg_catalog.clock_timestamp()-interval '60 seconds'
        and m.observed_at > pg_catalog.clock_timestamp()-interval '60 seconds' order by m.name,w.id) models;
  elsif p_request->>'operation' = 'ps' then
    select pg_catalog.jsonb_build_object('models',coalesce(pg_catalog.jsonb_agg(model),'[]')) into response from (
      select distinct model from oshepherd.workers w cross join lateral pg_catalog.jsonb_array_elements(coalesce(w.running->'models','[]')) model
        where w.cluster_id = caller.cluster_id and w.revoked_at is null and w.heartbeat_at > pg_catalog.clock_timestamp()-interval '60 seconds') models;
  elsif p_request->>'operation' = 'version' then
    select w.version into response from oshepherd.workers w where w.cluster_id = caller.cluster_id and w.revoked_at is null
      and w.heartbeat_at > pg_catalog.clock_timestamp()-interval '60 seconds' order by w.id limit 1;
    if response is null then response := '{}'; end if;
  elsif p_request->>'operation' = 'show' then
    if pg_catalog.jsonb_typeof(p_request->'model') is distinct from 'string' then raise sqlstate 'PT422' using message = 'invalid_request'; end if;
    model_name := p_request->>'model'; if pg_catalog.strpos(model_name,':') = 0 then model_name := model_name || ':latest'; end if;
    select m.show into response from oshepherd.worker_models m join oshepherd.workers w on w.id = m.worker_id
      where w.cluster_id = caller.cluster_id and w.revoked_at is null and w.heartbeat_at > pg_catalog.clock_timestamp()-interval '60 seconds'
        and m.observed_at > pg_catalog.clock_timestamp()-interval '60 seconds' and m.name = model_name order by w.id limit 1;
    -- Workers may hold different builds of one name; show the first one.
    if response is null then raise sqlstate 'PT404' using message = 'model_not_found'; end if;
  else raise sqlstate 'PT422' using message = 'invalid_request'; end if;
  return oshepherd.answer(pg_catalog.jsonb_build_object('response',response));
end $$;

-- Release record. Hash covers the bytes preceding this marker.
insert into oshepherd.release_migrations(version,sha256,fingerprint) values('20261206000100','bd1faa53d89a187457b95d9bf0b7997c82ec9132a623c50f8e18a8d3ebbd24be',oshepherd.schema_fingerprint());
