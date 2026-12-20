class ConnectionStore:
    def __init__(self, config_store):
        self.config_store=config_store
        self.lock=config_store.lock
    def read(self):
        data=self.config_store.read_json('connections.json',{'schema_version':1,'connections':[]})
        if data.get('schema_version') != 1 or not isinstance(data.get('connections'),list):
            raise ValueError('连接配置格式或版本无效')
        if not self.config_store.path('connections.json').exists():
            self.write(data)
        return data
    def write(self,data): self.config_store.write_json('connections.json',data)
