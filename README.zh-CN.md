# SWE-SessionSift

**从软件工程会话恢复有来源依据的任务，验证评价器，再执行、捕获和评估 Agent。**
同一套 Python 内核，提供 CLI、Python API、MCP 和可安装的 Agent Skill。

[English](README.md) · [协议与数据格式](docs/protocol.md) ·
[Agent 接入](docs/agents.md) · [扩展接口](docs/extensions.md)

独立整理的匿名任务包及可复现原生验收入口见 [datasets](datasets/README.md)。
每包分别保留来源许可、完整输入、参考、验收和固定运行环境；不把框架示例、
历史 R5/R6 或仅有题目的库存当作已通过发布核验的数据。

## 这是什么版本

这是统一的公开 **0.3.0 框架**，不是旧 0.1 SDK，也不是旧 0.2 离线文本验证包。
新版本使用自己的完整协议，不依赖作者机器、本地研究目录、公司模型服务或私有数据。
未复制受限研究引擎、历史 Case、模型回复、凭据或旧 Git 历史。

```text
会话与明确来源
 → 规范化 / 独立任务边界
 → 原始需求 / 独立证据 / GT claims / criteria
 → 公开输入与交付合同
 → 六类校准 / 两个独立角色的审阅记录
 → 不可变任务
 → 仅公开输入的 Candidate
 → 完整捕获 / 单独认领的评价
 → 结果与可审计收据
```

## 两分钟开始

需要 Python 3.10+。基础框架只依赖标准库。

```sh
git clone https://github.com/HarminChee/SWE-SessionSift.git
cd SWE-SessionSift
python -m pip install -e .
swe-sessionsift demo --profile answer --output demo-output
```

这个命令会完成规范化、恢复、六类校准、审阅绑定、准入、Candidate 捕获、判分和审计，
在新目录中保存各阶段 JSON，并输出 `SOLVED`。

**示例使用脚本 Candidate 和明确标注的合成审阅，不调用模型，不是研究评测成绩。**
输出目录不可覆盖，重复试用请选新目录。

```sh
swe-sessionsift demo --profile files --output demo-output/files
swe-sessionsift demo --profile multi-turn --output demo-output/multi-turn
```

前者真实交付文件快照；后者在第一轮提交之后才释放第二轮需求与文件。
需要观察完整构造格式时：

```sh
swe-sessionsift example --profile files --output construction-request.json
swe-sessionsift prepare --input construction-request.json --output draft.json
```

## 让 Agent 使用

```sh
python -m pip install -e ".[mcp]"
```

本仓库已包含 `.agents/skills/swe-sessionsift`。安装到另一个工作区时，在该工作区运行：

```sh
swe-sessionsift install-skill --to .agents/skills
```

MCP 客户端的构造端配置：

```json
{
  "mcpServers": {
    "sessionsift-curator": {
      "command": "swe-sessionsift-mcp",
      "args": ["--role", "curator"]
    }
  }
}
```

VS Code 使用顶层 `servers`，见 [配置示例](examples/mcp.vscode.json)。
构造端可以查看协议、规范化、定位请求、准备草案和查看完整审阅包，
但不能批准自己、任意读宿主文件或启动 Candidate。

Candidate 必须使用**独立的上下文和 MCP 连接**：

```sh
swe-sessionsift-mcp --role candidate --case private-case.json --study .sessionsift/run
```

它只能看到当前已释放的请求和文件，通过工具读取、修改和提交。
没有评价器、GT、校准答案或未来轮次访问权限，也不能自我判分。
只有宿主显式指定不可变 Docker 镜像时，才提供 `run_command`；
不存在降级为宿主 shell 的路径。

## 真实代码行为验证

```sh
docker pull python:3.12-slim
docker image inspect python:3.12-slim --format '{{.Id}}'
swe-sessionsift demo --profile native --image sha256:YOUR_IMAGE_ID --output demo-output/native
```

用实际完整镜像 ID 替换占位值。框架不自动拉取镜像。
原生示例修改 Python 函数，对正例、等价实现、反例和最终提交实际执行行为测试；
隐藏 checker 只在独立 evaluator 容器中出现。
容器使用无网络、非 root、只读根、权限收缩、资源和时间上限，并核验实际配置。
Windows 的 Docker 若位于 WSL，可指定 `--wsl-distro DISTRO_NAME`。

文件断言只是显式文件内容合同的参考 checker，不能冒充通用代码正确性验证。
理解、规划和自由文本任务可以接入两个独立 Judge 适配器，要求引用真实来源及实际答案，
而不是把 GT 当成 Candidate 已经说过的内容。

## 严格区分的状态

- Session、候选任务、草案、已校准任务、准入任务和实际运行不同。
- `SOLVED`、`UNSOLVED`、`NOT_EVALUABLE`、`INFRA_ERROR` 不互相替代。
- 没有完整捕获、输出协议错误和中断保留为独立运行状态。
- 每个 study 内，同一 Case 只能保留一次 Candidate 认领，同一 run 只能认领一次评分。
- 模型 Judge 必须使用持久化角色账本；先捕获再校验，保留已完成的另一个角色，不自动重抽。
- 认领不证明真实模型已被调用，脚本/replay 不冒充真实 Agent。
- 哈希不证明来源真实性，两个名字不证明审阅身份或独立性，这些由可信宿主管理。
- 隐私正则仅发现部分风险，不是自动匿名化或公开授权。

默认配置不处理符号链接、子模块、缺失历史环境的自动恢复或任意在线部署副作用。
完整框架不等于所有历史研究后端已经移植，更不等于任何新 Task 自动具备科学有效性。
边界详见 [公开版本说明](docs/release-boundary.md)。

## 开发和验证

```sh
python -m pip install -e ".[dev,mcp]"
python -m unittest discover -s tests -v
ruff check .
python -m build
```

默认测试仅使用合成输入；实际 Docker 测试需要显式启用，见
[验证说明](docs/validation.md)。测试不会联系模型端点。
真实会话、私有 Case、评价器输入和运行目录不应提交到仓库。

附有[尚未启用的 GitHub Actions 模板](examples/ci.github-actions.yml)。
具备工作流修改授权的维护者可将其安装到 `.github/workflows/ci.yml`。
首次发布不声称已经运行或通过 GitHub 托管的 CI。

MIT 许可证，来源与分发边界见 [NOTICE](NOTICE)。
