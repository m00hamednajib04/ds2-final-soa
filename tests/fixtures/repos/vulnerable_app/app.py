import os
import pickle
import sqlite3
import subprocess

import yaml
import requests
import hashlib

DEBUG = True
DB_PASSWORD = "SuperSecret123!"
AWS_ACCESS = "AKIAABCDEFGHIJKLMNOP"


def run(cmd):
    return subprocess.run(cmd, shell=True)


def legacy(cmd):
    os.system(cmd)


def load_session(blob):
    return pickle.loads(blob)


def config(text):
    return yaml.load(text)


def calc(expr):
    return eval(expr)


def find_user(conn, name):
    return conn.execute(f"SELECT * FROM users WHERE name = '{name}'").fetchall()


def fetch(url):
    return requests.get(url, verify=False)


def hash_password(pw):
    return hashlib.md5(pw.encode()).hexdigest()
