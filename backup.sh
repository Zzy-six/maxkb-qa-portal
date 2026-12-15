#!/bin/bash
# ============================================================
# MaxKB 向量知识库每日自动备份脚本
# 作用：在线转储 PostgreSQL(pgvector) 向量知识库 + 归档网关与编排配置
# ============================================================
set -e
cd "$(dirname "$0")"

DATE=$(date +%Y%m%d_%H%M)
mkdir -p ./backups

echo "[$(date '+%F %T')] 开始备份 MaxKB 向量知识库..."

# 1. 在线完整转储内置 PostgreSQL（含知识分段向量、应用配置、会话记录）
docker exec -e PGPASSWORD="${PG_PASSWORD:?请先导出 PG_PASSWORD 环境变量}" mk-app \
  pg_dump -h 127.0.0.1 -U root -d maxkb --no-owner > ./backups/maxkb_vector_db_${DATE}.sql
echo "  向量数据库转储完成: maxkb_vector_db_${DATE}.sql"

# 2. 打包网关与编排配置
tar -czf ./backups/maxkb_conf_${DATE}.tar.gz ./nginx.conf ./docker-compose.yml
echo "  配置归档完成: maxkb_conf_${DATE}.tar.gz"

# 3. 清理 7 天前的过期备份
find ./backups -type f -mtime +7 -delete
echo "  已清理 7 天前的过期备份"

# 4. 输出备份目录状态
ls -lh ./backups
echo "[$(date '+%F %T')] 备份任务完成"
