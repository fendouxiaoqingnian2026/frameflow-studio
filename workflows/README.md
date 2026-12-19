# ComfyUI 工作流模板

`providers/comfyui.py` 用的是 **API 格式** 工作流（不是 UI 格式），并在 JSON 里保留占位符：

| 占位符 | 含义 | 用于 |
| --- | --- | --- |
| `{{PROMPT}}` | 正向提示词 | 出图 / 出片 |
| `{{NEGATIVE}}` | 负面提示词 | 出图 |
| `{{SEED}}` | 固定 seed（跨镜头一致性的关键） | 出图 / 出片 |
| `{{WIDTH}}` `{{HEIGHT}}` | 输出分辨率 | 出图 |
| `{{IMAGE}}` | 已上传到 ComfyUI 的输入图名 | 图生视频 |
| `{{FRAMES}}` `{{SECONDS}}` | 帧数 / 秒数 | 图生视频 |
| `{{MOTION}}` | 运动强度（0–1） | 图生视频 |

## 怎么用自己的工作流
1. 在 ComfyUI 里把工作流调到满意；
2. 菜单 **Workflow → Export (API)**，存成 `*.api.json`；
3. 用上面表格里的占位符替换对应字段（文本、seed、宽高、输入图名）；
4. 把路径写进 `.env`：
   ```
   COMFYUI_IMAGE_WORKFLOW=workflows/my_flux.api.json
   COMFYUI_VIDEO_WORKFLOW=workflows/my_wan_i2v.api.json
   ```

仓库自带的两份是**结构参考**：节点类名与连接按其本地版本可能不同（ComfyUI 迭代很快），
所以请以你自己导出并跑通的 API JSON 为准，再把占位符填进去。
