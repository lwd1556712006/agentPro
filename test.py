from Utils.ChromaUtils import ChromaUtil

if __name__ == "__main__":
    # ========== 本地持久化模式 ==========
    # chroma = ChromaUtil(persist_path="./chroma_db")

    # ========== 远程服务模式（启动了 chroma run --host 0.0.0.0） ==========
    chroma = ChromaUtil(host="192.168.214.200", port=30810)

    # 1. 创建/获取集合，指定余弦距离
    coll = chroma.get_or_create_collection(
        collection_name="knowledge_base_test_test",
        metadata={"hnsw:space": "cosine"}
    )

    # 2. 插入数据
    chroma.add(
        collection_name="knowledge_base_test",
        ids=["doc_001", "doc_002"],
        documents=["Vastbase是基于PostgreSQL的兼容型数据库", "Chroma是轻量向量数据库"],
        metadatas=[{"source": "db_note"}, {"source": "vector_note"}]
    )

    # 3. 向量查询
    result = chroma.query(
        collection_name="knowledge_base_test",
        query_texts=["向量数据库是什么"],
        n_results=2
    )
    print(result)

    # 4. upsert 更新
    chroma.upsert(
        collection_name="knowledge_base_test",
        ids=["doc_001"],
        documents=["Vastbase是PG内核，兼容Oracle语法的国产数据库"],
        metadatas=[{"source": "db_note", "tag": "vastbase"}]
    )

    # 5. 统计数量
    print("总数：", chroma.count("knowledge_base_test"))

    # 6. 按metadata过滤查询
    filter_res = chroma.get(
        collection_name="knowledge_base_test",
        where={"source": "db_note"}
    )
    print(filter_res)
