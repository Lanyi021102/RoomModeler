# 照片建模 · RoomModeler

一个把室内照片转成可编辑三维场景的 Mac 工具。墙体、地板、窗户和家具分别建模，可以逐件查看、在 Blender 中编辑，也可以导入配套的 Godot 关卡编辑器。单张照片生成的尺寸和遮挡部分按画面线索估算。

## 使用 Mac 版

从 [GitHub Releases](https://github.com/Lanyi021102/RoomModeler/releases) 下载 Mac 压缩包，解压后打开「照片建模」。0.6.0 的下载版适用于搭载 Apple 芯片、运行 macOS 13 或更高版本的 Mac。

1. 在「设置」中检查 Codex 登录状态并选择 Blender。生成模型需要本机可用的 Codex CLI 和 Blender。
2. 添加 HEIC、JPG 或 PNG 照片，选择建模精细度，点击「生成初模」。
3. 在三维视图中检查构件，按需细化材质，再导出含 GLB 和 Blender 工程的压缩包。右上角「模型库」可重新打开本机已有项目。

## 从源码构建

安装 macOS 命令行开发工具及 Node.js/npm 后，在仓库根目录运行：

```sh
bash room-modeler/build.sh
```

生成的应用位于 `outputs/照片建模.app`。更多操作见[使用说明](room-modeler/README.md)。

## 开题演示示例

[落地窗双层床卧室](examples/bunk-room/)包含输入照片与生成模型的对照图、工作台截图和现场演示步骤。完整的模型与材质可在同一版本的 Release 中下载。

![单张照片、初模与细化模型](examples/bunk-room/comparison.png)
