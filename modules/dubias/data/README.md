# Dubias 离线指纹库

`data.bin` 是 `lmfpd` SDK 从公开参考数据生成的完整缓存，包含模型目录和评分器数据，不包含用户连接、密钥或模型权重。`manifest.json` 记录数据构建时间、SDK 版本、来源、大小和 SHA-256 校验值。

来源：[Dubias](https://github.com/Ikaleio/dubias)，[官方数据源](https://lm.ikale.io/data/)，[镜像](https://cdn.jsdmirror.com/npm/lmfpd-data@latest/)。随包保留上游 MIT [许可证](LICENSE)。

运行时只读此目录。首次在线加载失败或手动在线更新失败后，校验包完整性与 SDK 兼容性，将较新的内置包原子安装到用户缓存；已有相同或更新版本不替换。显式配置本地库目录时仍使用该目录，不自动切换。

维护者更新命令：

```powershell
.venv/Scripts/python.exe scripts/update_dubias_bundle.py
```

更新后运行 `tests/test_dubias_offline.py`，把数据文件与清单一起纳入版本控制。不需要 Git LFS，不需要运行时解压工具。内置包只随项目发布更新，离线环境无法获取发布之后的新指纹。
