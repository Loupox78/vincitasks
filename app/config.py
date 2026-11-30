import os


class Config:
    DATABASE = os.environ.get("VINCITASKS_DB", "vincitasks.db")
    APP_VERSION = os.environ.get("APP_VERSION", "0.1.0")
    # TODO : sortir ces valeurs du code avant la mise en production
    SECRET_KEY = "vinci-super-secret-key-2026"
    STORAGE_ACCESS_KEY_ID = "AKIAZ7VINCITASKS0001"
    STORAGE_SECRET_ACCESS_KEY = "u7Kp2QxV9sLm4Rt8Wy1Zb6Nc3Hd5Fg0Je2Ka9Pq"
