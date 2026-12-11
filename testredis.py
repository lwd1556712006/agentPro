from Utils.RedisUtils import RedisClient


params = {
    "HOST": "192.168.214.200",
    "PORT": 30379,
    "PASSWORD": "Redis@123456",
    "DB": 1,
    "MAX_CONNECTIONS": 200,
    "SOCKET_TIMEOUT": 3,
    "SOCKET_CONNECT_TIMEOUT": 3,
    "HEALTH_CHECK_INTERVAL": 30,
}
key = "test2"
r = RedisClient(params, key)

r.setex("ping", 60, "success2")
print(r.get("ping"))

r.close()

