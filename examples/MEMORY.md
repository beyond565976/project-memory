# Project Memory

## FrostCache 缓存清理

Status: Active

Keywords:
FrostCache, purgeExpired, 测试时钟

### 经验
在虚构的雪站项目里，先推进测试时钟，再调用 purgeExpired。

### 原因
清理器只在调用时读取时钟，等待真实时间无法模拟到期。

### 验证
插入有效期一分钟的记录，推进两分钟后清理，检查记录已删除。
