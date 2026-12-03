# 部署（systemd）

把「每 6 小时刷新一次订阅」做成长驻服务。产物是 `sub.yaml`，可以直接喂给 mihomo。

## 安装

```bash
sudo ./deploy/install.sh
sudo vi /etc/yunti-fetch/env       # 填 YT_EMAIL / YT_PASSWORD
sudo systemctl start yunti-fetch.service
```

## 目录约定

| 路径 | 内容 | 权限 |
|---|---|---|
| `/opt/yunti` | 代码 | 755 |
| `/etc/yunti-fetch/env` | 账号 | 600 |
| `/var/lib/yunti/sub.yaml` | 产物（订阅配置） | 600 |
| `/var/lib/yunti/certs` | 从客户端提取的证书 | 600 |

## 为什么产物不覆盖上一次

`yunti-fetch.sh` 先把结果写进临时目录，只有**新产物存在且非空**才原子替换。
订阅源站抖动时，你手上那份仍然可用。

## 卸载

```bash
systemctl disable --now yunti-fetch.timer
rm -rf /opt/yunti /etc/yunti-fetch /var/lib/yunti
```

## 注意

- 一次拉取 = 一次令牌消耗。**不要**把刷新间隔设得太短（厂商有单次令牌语义）。
- 证书是 deployment 级的：机场换证后要重新跑 `tools/extract_embedded.py`。
- 这台机器上 `sub.yaml` 等同节点凭据，别放进任何同步目录。
