-- 对话历史持久化表（配合 Utils/CacheStore.py 使用）
-- 在 MySQL 客户端执行：mysql -h 192.168.214.200 -P 30306 -u sqlsearch -p sql_rag_db < chat_history.sql

CREATE TABLE IF NOT EXISTS chat_history (
    session_id VARCHAR(128) NOT NULL COMMENT '会话标识，对应 Redis key 的名称部分',
    messages   JSON NOT NULL COMMENT '对话历史，元素为 {role, content}',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    PRIMARY KEY (session_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='对话历史持久化表';

-- 验证
-- SELECT session_id, JSON_LENGTH(messages) AS turns, updated_at FROM chat_history;
