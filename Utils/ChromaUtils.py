# chroma 工具类

import chromadb
from chromadb.config import Settings


class ChromaUtil:
    """
    Chroma 1.5.9 工具类
    支持两种模式：本地持久化存储 / 连接远程chroma http服务端
    无参数类型注解版本
    """

    def __init__(
        self,
        persist_path=None,
        host=None,
        port=8000,
        ssl=False,
        tenant="default_tenant",
        database="default_database"
    ):
        """
        初始化客户端，二选一：本地持久化 或者 远程服务
        参数：
            persist_path: 本地向量库文件夹路径，填写该参数则启用本地持久化模式
            host: chroma服务端ip/域名，填写该参数则启用远程http连接模式
            port: 远程服务端口，默认8000
            ssl: 是否开启https，默认False
            tenant: 租户名称，默认default_tenant
            database: 库名，默认default_database
        """
        self.persist_path = persist_path
        self.host = host
        self.port = port
        self.ssl = ssl
        self.tenant = tenant
        self.database = database

        if self.persist_path is not None:
            self.client = chromadb.PersistentClient(
                path=self.persist_path,
                settings=Settings(),
                tenant=self.tenant,
                database=self.database
            )
        elif self.host is not None:
            self.client = chromadb.HttpClient(
                host=self.host,
                port=self.port,
                ssl=self.ssl,
                tenant=self.tenant,
                database=self.database
            )
        else:
            raise ValueError("必须指定 persist_path(本地) 或者 host(远程服务)")

    def heartbeat(self):
        """

        :return: 判断向量库是否健康，返回时间戳
        """
        return self.client.heartbeat()

    def list_collections(self):
        """
        功能：查询当前租户+数据库下全部集合名称
        返回：集合名称列表
        """
        colls = self.client.list_collections()
        return [c.name for c in colls]

    def get_or_create_collection(
        self,
        collection_name,
        embedding_function=None,
        metadata=None
    ):
        """
        功能：获取集合，不存在则自动新建集合
        参数：
            collection_name: 集合名称
            embedding_function: 向量化函数，不传则使用chroma默认all-MiniLM-L6-v2
            metadata: 集合元信息，常用配置 {"hnsw:space": "cosine"} 余弦距离；可选 l2 / ip
        返回：collection对象
        """
        coll = self.client.get_or_create_collection(
            name=collection_name,
            embedding_function=embedding_function,
            metadata=metadata
        )
        return coll

    def add(
        self,
        collection_name,
        ids,
        documents=None,
        embeddings=None,
        metadatas=None
    ):
        """
        功能：新增数据，id重复会直接报错，适合全新插入
        参数：
            collection_name: 集合名称
            ids: 文档唯一id列表，字符串数组，不能重复
            documents: 原文文本列表，不传embedding时，内部自动向量化
            embeddings: 外部提前计算好的向量列表，[[float,float...],...]
            metadatas: 每条数据对应的元数据字典列表，用于后续过滤查询
        """
        coll = self.get_or_create_collection(collection_name)
        coll.add(
            ids=ids,
            documents=documents,
            embeddings=embeddings,
            metadatas=metadatas
        )

    def query(
        self,
        collection_name,
        query_texts=None,
        query_embeddings=None,
        n_results=5,
        where=None,
        where_document=None,
        include=None
    ):
        """
        功能：向量相似度检索（核心查询方法）
        参数：
            collection_name: 集合名称
            query_texts: 查询文本列表，自动转向量检索
            query_embeddings: 外部向量查询，和query_texts二选一
            n_results: 返回相似结果数量，默认5
            where: metadata过滤条件，{"key":"value"}
            where_document: 文档内容过滤条件
            include: 指定返回字段，默认 ["documents", "metadatas", "distances"]
                     可选追加 embeddings
        返回：相似度结果字典，包含文档、元数据、距离分数
        """
        if include is None:
            include = ["documents", "metadatas", "distances"]
        coll = self.get_or_create_collection(collection_name)
        res = coll.query(
            query_texts=query_texts,
            query_embeddings=query_embeddings,
            n_results=n_results,
            where=where,
            where_document=where_document,
            include=include
        )
        return res

    def get(
        self,
        collection_name,
        ids=None,
        where=None,
        limit=None,
        offset=None,
        include=None
    ):
        """
        功能：按id或者元数据条件查询，**不做向量相似度匹配**，精确过滤
        参数：
            collection_name: 集合名称
            ids: 指定id列表查询
            where: metadata过滤条件
            limit: 返回条数限制
            offset: 偏移量，分页使用
            include: 返回字段，默认 ["documents", "metadatas"]
        返回：匹配的数据结果
        """
        if include is None:
            include = ["documents", "metadatas"]
        coll = self.get_or_create_collection(collection_name)
        return coll.get(ids=ids, where=where, limit=limit, offset=offset, include=include)

    def update(
        self,
        collection_name,
        ids,
        documents=None,
        embeddings=None,
        metadatas=None
    ):
        """
        功能：更新已有id的数据，id不存在会报错
        参数：
            collection_name: 集合名称
            ids: 需要更新的id列表
            documents: 新的原文
            embeddings: 新向量
            metadatas: 新元数据
        """
        coll = self.get_or_create_collection(collection_name)
        coll.update(
            ids=ids,
            documents=documents,
            embeddings=embeddings,
            metadatas=metadatas
        )

    def upsert(
        self,
        collection_name,
        ids,
        documents=None,
        embeddings=None,
        metadatas=None
    ):
        """
        功能：存在则更新，不存在则插入，日常优先推荐使用这个，避免判断id是否存在
        参数：同add、update
        """
        coll = self.get_or_create_collection(collection_name)
        coll.upsert(
            ids=ids,
            documents=documents,
            embeddings=embeddings,
            metadatas=metadatas
        )

    def delete(
        self,
        collection_name,
        ids=None,
        where=None
    ):
        """
        功能：删除数据，按id删除 或者 按metadata条件批量删除
        参数：
            collection_name: 集合名称
            ids: 需要删除的id列表
            where: 按元数据条件批量删除，谨慎使用
        """
        coll = self.get_or_create_collection(collection_name)
        coll.delete(ids=ids, where=where)

    def count(self, collection_name):
        """
        功能：统计集合内文档总条数
        参数：
            collection_name: 集合名称
        返回：数字，文档总数
        """
        coll = self.get_or_create_collection(collection_name)
        return coll.count()

    def drop_collection(self, collection_name):
        """
        功能：删除整个集合，集合内所有数据全部清空，高危操作
        参数：
            collection_name: 集合名称
        """
        self.client.delete_collection(name=collection_name)
