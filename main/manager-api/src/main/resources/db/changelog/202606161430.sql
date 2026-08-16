UPDATE `ai_model_config`
SET `is_default` = 0
WHERE `model_type` IN ('LLM', 'llm');

DELETE FROM `ai_model_config` WHERE `id` = 'LLM_EscortAgentLLM';
INSERT INTO `ai_model_config`
  (`id`, `model_type`, `model_code`, `model_name`, `is_default`, `is_enabled`, `config_json`, `doc_link`, `remark`, `sort`, `updater`, `update_date`, `creator`, `create_date`)
VALUES
  (
    'LLM_EscortAgentLLM',
    'LLM',
    'EscortAgentLLM',
    '车辆押运 Agent（MiMo V2.5 Pro）',
    1,
    1,
    '{"type":"openai","base_url":"http://host.docker.internal:8010/v1","model_name":"escort-agent","api_key":"escort-agent-local","temperature":0.2,"max_tokens":500,"top_p":1,"top_k":0,"frequency_penalty":0,"include_session_user":true}',
    NULL,
    '车辆押运业务 Agent，本地 FastAPI 服务兼容 OpenAI Chat Completions；内部调用 Xiaomi MiMo V2.5 Pro。',
    0,
    NULL,
    NOW(),
    NULL,
    NOW()
  );

UPDATE `ai_agent`
SET `llm_model_id` = 'LLM_EscortAgentLLM', `updated_at` = NOW()
WHERE `llm_model_id` IN ('LLM_XiaomiMiMoPro', 'LLM_ChatGLMLLM') OR `llm_model_id` IS NULL;

UPDATE `ai_agent_template`
SET `llm_model_id` = 'LLM_EscortAgentLLM', `updated_at` = NOW()
WHERE `llm_model_id` IN ('LLM_XiaomiMiMoPro', 'LLM_ChatGLMLLM') OR `llm_model_id` IS NULL;
