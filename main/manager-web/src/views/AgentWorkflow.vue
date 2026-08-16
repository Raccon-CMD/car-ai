<template>
  <div class="workflow-page">
    <HeaderBar />

    <main class="workflow-shell">
      <section class="workflow-toolbar">
        <div>
          <h2 class="page-title">本地 Agent 编排</h2>
          <div class="page-meta">
            <el-tag size="mini" :type="assessment.recommendation === 'not_now' ? 'success' : 'warning'">
              {{ assessment.title || 'LangGraph 评估' }}
            </el-tag>
            <span>{{ config.routing_mode }}</span>
          </div>
        </div>
        <div class="toolbar-actions">
          <el-button icon="el-icon-refresh" :loading="loading" @click="loadWorkflow">刷新</el-button>
          <el-button icon="el-icon-refresh-left" @click="resetWorkflow">重置</el-button>
          <el-button type="primary" icon="el-icon-check" :loading="saving" @click="saveWorkflow">保存</el-button>
        </div>
      </section>
      <el-alert
        v-if="validationWarnings.length"
        class="workflow-alert"
        type="warning"
        :closable="false"
        show-icon
      >
        <template slot="title">{{ validationWarnings.join("；") }}</template>
      </el-alert>

      <section class="workflow-layout" v-loading="loading">
        <div class="flow-panel">
          <div class="panel-head">
            <h3>执行流程</h3>
            <span>{{ orderedNodes.length }} 个节点</span>
          </div>

          <div class="flow-map">
            <div v-for="group in nodeGroups" :key="group.key" class="flow-stage">
              <div class="stage-head">
                <strong>{{ group.title }}</strong>
                <span>{{ group.nodes.length }} 个</span>
              </div>
              <div class="stage-nodes">
                <button
                  v-for="node in group.nodes"
                  :key="node.id"
                  type="button"
                  class="flow-node"
                  :class="nodeClass(node)"
                  @click="activeNodeId = node.id"
                >
                  <span class="node-index">{{ node.position }}</span>
                  <span class="node-kind">{{ node.kind }}</span>
                  <strong>{{ node.label }}</strong>
                  <small>{{ node.description }}</small>
                  <em v-if="node.rule_summary">{{ node.rule_summary }}</em>
                  <span class="node-lock" v-if="node.locked">固定</span>
                  <span v-if="traceMap[node.id]" class="trace-label">
                    {{ statusText(traceMap[node.id].status) }}
                  </span>
                </button>
              </div>
            </div>
          </div>

          <div class="selected-node" v-if="activeNode">
            <div>
              <span>{{ activeNode.label }}</span>
              <strong>{{ nodeEnabled(activeNode.id) ? '启用' : '关闭' }}</strong>
            </div>
            <p>{{ activeNode.side_effect }}</p>
          </div>
        </div>

        <aside class="editor-panel">
          <el-tabs v-model="activeTab" @tab-click="handleTabClick">
            <el-tab-pane label="节点" name="nodes">
              <div class="node-list">
                <div v-for="group in nodeGroups" :key="`edit-${group.key}`" class="node-edit-group">
                  <div class="node-edit-head">
                    <strong>{{ group.title }}</strong>
                    <span>{{ groupHint(group.key) }}</span>
                  </div>
                  <div
                    v-for="node in group.nodes"
                    :key="`row-${node.id}`"
                    class="node-row"
                    :class="{ 'is-fixed': node.locked, 'is-router': node.phase === 'router' }"
                    @click="activeNodeId = node.id"
                  >
                    <div class="node-row-main">
                      <span class="drag-index">{{ node.position }}</span>
                      <div>
                        <strong>{{ node.label }}</strong>
                        <small>{{ node.id }}</small>
                      </div>
                    </div>
                    <div class="node-row-actions">
                      <el-tag v-if="node.locked" size="mini" type="info">{{ fixedNodeText(node) }}</el-tag>
                      <el-switch
                        v-model="config.nodes[node.id].enabled"
                        :disabled="node.locked"
                        @click.native.stop
                      ></el-switch>
                      <template v-if="node.phase === 'router' && !node.locked">
                        <el-button
                          icon="el-icon-arrow-up"
                          circle
                          size="mini"
                          :disabled="!canMoveNode(node, -1)"
                          @click.stop="moveNode(node.id, -1)"
                        ></el-button>
                        <el-button
                          icon="el-icon-arrow-down"
                          circle
                          size="mini"
                          :disabled="!canMoveNode(node, 1)"
                          @click.stop="moveNode(node.id, 1)"
                        ></el-button>
                      </template>
                      <span v-else class="fixed-note">顺序固定</span>
                    </div>
                  </div>
                </div>
              </div>
            </el-tab-pane>

            <el-tab-pane label="规则" name="rules">
              <div class="rule-section">
                <div class="section-title">任务查询关键词</div>
                <div class="tag-cloud">
                  <el-tag
                    v-for="(keyword, index) in config.rules.task_query_keywords"
                    :key="`task-${keyword}`"
                    closable
                    @close="removeKeyword('task_query_keywords', index)"
                  >
                    {{ keyword }}
                  </el-tag>
                </div>
                <div class="inline-editor">
                  <el-input v-model="newTaskKeyword" size="small" placeholder="关键词" @keyup.enter.native="addTaskKeyword" />
                  <el-button icon="el-icon-plus" size="small" @click="addTaskKeyword"></el-button>
                </div>
              </div>

              <div class="rule-section">
                <div class="section-title">应急关键词</div>
                <div class="tag-cloud">
                  <el-tag
                    v-for="(keyword, index) in config.rules.emergency_keywords"
                    :key="`em-${keyword}`"
                    type="warning"
                    closable
                    @close="removeKeyword('emergency_keywords', index)"
                  >
                    {{ keyword }}
                  </el-tag>
                </div>
                <div class="inline-editor">
                  <el-input v-model="newEmergencyKeyword" size="small" placeholder="关键词" @keyup.enter.native="addEmergencyKeyword" />
                  <el-button icon="el-icon-plus" size="small" @click="addEmergencyKeyword"></el-button>
                </div>
              </div>

              <div class="rule-section">
                <div class="section-title">状态关键词</div>
                <el-table :data="statusKeywordRows" size="mini" class="status-table" height="220">
                  <el-table-column prop="keyword" label="关键词" min-width="120"></el-table-column>
                  <el-table-column label="状态" min-width="150">
                    <template slot-scope="scope">
                      <el-select
                        size="mini"
                        :value="scope.row.status"
                        @change="updateStatusKeyword(scope.row.keyword, $event)"
                      >
                        <el-option
                          v-for="item in statusOptions"
                          :key="item.value"
                          :label="item.label"
                          :value="item.value"
                        ></el-option>
                      </el-select>
                    </template>
                  </el-table-column>
                  <el-table-column label="" width="54">
                    <template slot-scope="scope">
                      <el-button
                        icon="el-icon-delete"
                        circle
                        size="mini"
                        @click="removeStatusKeyword(scope.row.keyword)"
                      ></el-button>
                    </template>
                  </el-table-column>
                </el-table>
                <div class="inline-editor status-add">
                  <el-input v-model="newStatusKeyword" size="small" placeholder="关键词" @keyup.enter.native="addStatusKeyword" />
                  <el-select v-model="newStatusValue" size="small">
                    <el-option
                      v-for="item in statusOptions"
                      :key="item.value"
                      :label="item.label"
                      :value="item.value"
                    ></el-option>
                  </el-select>
                  <el-button icon="el-icon-plus" size="small" @click="addStatusKeyword"></el-button>
                </div>
              </div>
            </el-tab-pane>

            <el-tab-pane label="试运行" name="preview">
              <el-form label-position="top" class="preview-form">
                <el-form-item label="设备 ID">
                  <el-input v-model="testForm.device_id" size="small"></el-input>
                </el-form-item>
                <el-form-item label="用户输入">
                  <el-input v-model="testForm.text" type="textarea" :rows="3"></el-input>
                </el-form-item>
                <div class="example-row">
                  <el-button size="mini" @click="setPreviewExample('我已经出车')">状态确认</el-button>
                  <el-button size="mini" @click="setPreviewExample('先不要出车')">否定拦截</el-button>
                  <el-button size="mini" @click="setPreviewExample('un1203 泄漏怎么处理')">应急查询</el-button>
                  <el-button size="mini" @click="setPreviewExample('查一下当前任务')">任务查询</el-button>
                </div>
                <el-form-item label="Metadata JSON">
                  <el-input v-model="testForm.metadataText" type="textarea" :rows="4"></el-input>
                </el-form-item>
                <div class="preview-actions">
                  <el-switch v-model="testForm.execute" active-text="允许外部调用"></el-switch>
                  <el-button type="primary" icon="el-icon-video-play" :loading="previewLoading" @click="runPreview">
                    运行
                  </el-button>
                </div>
              </el-form>

              <div v-if="previewResult" class="preview-result">
                <div class="answer-box">{{ previewResult.answer }}</div>
                <div class="trace-list">
                  <div v-for="step in previewResult.trace" :key="`${step.node_id}-${step.status}`" class="trace-row">
                    <span class="trace-dot" :class="`is-${step.status}`"></span>
                    <strong>{{ step.label }}</strong>
                    <em>{{ statusText(step.status) }}</em>
                    <small>{{ step.detail }}</small>
                    <div v-if="hasStepData(step)" class="trace-data">
                      <el-tag v-if="ragLabel(step.data)" size="mini" :type="ragTagType(step.data.rag, step.data.reason)">
                        {{ ragLabel(step.data) }}
                      </el-tag>
                      <el-tag v-if="step.data.knowledge_source" size="mini" type="info">
                        {{ sourceText(step.data.knowledge_source) }}
                      </el-tag>
                      <el-tag v-if="step.data.context_chars" size="mini" type="info">
                        上下文 {{ step.data.context_chars }} 字
                      </el-tag>
                      <span v-if="compactParams(step.data.extracted_params)" class="param-summary">
                        {{ compactParams(step.data.extracted_params) }}
                      </span>
                    </div>
                  </div>
                </div>
              </div>
            </el-tab-pane>

            <el-tab-pane label="轨迹" name="traces">
              <div class="trace-filters">
                <el-input
                  v-model="traceFilters.device_id"
                  size="small"
                  clearable
                  placeholder="设备 ID"
                  @keyup.enter.native="loadTraces(true)"
                ></el-input>
                <el-select v-model="traceFilters.matched_node" size="small" clearable placeholder="命中节点">
                  <el-option
                    v-for="node in orderedNodes"
                    :key="node.id"
                    :label="node.label"
                    :value="node.id"
                  ></el-option>
                </el-select>
                <el-select v-model="traceFilters.dry_run" size="small" clearable placeholder="调用类型">
                  <el-option label="预览" :value="true"></el-option>
                  <el-option label="真实" :value="false"></el-option>
                </el-select>
                <el-input
                  v-model="traceFilters.keyword"
                  size="small"
                  clearable
                  placeholder="关键词"
                  @keyup.enter.native="loadTraces(true)"
                ></el-input>
                <el-button icon="el-icon-search" size="small" type="primary" @click="loadTraces(true)">查询</el-button>
              </div>

              <el-table
                :data="traceList"
                size="mini"
                class="trace-table"
                height="390"
                highlight-current-row
                v-loading="traceLoading"
                @row-click="openTraceDetail"
              >
                <el-table-column label="时间" min-width="132">
                  <template slot-scope="scope">{{ formatTime(scope.row.created_at) }}</template>
                </el-table-column>
                <el-table-column prop="device_id" label="设备" min-width="110" show-overflow-tooltip></el-table-column>
                <el-table-column label="节点" min-width="110">
                  <template slot-scope="scope">
                    <el-tag size="mini" :type="scope.row.matched_node ? 'success' : 'info'">
                      {{ scope.row.matched_label || scope.row.matched_node || '未命中' }}
                    </el-tag>
                  </template>
                </el-table-column>
                <el-table-column label="类型" width="76">
                  <template slot-scope="scope">
                    <span>{{ scope.row.dry_run ? '预览' : '真实' }}</span>
                  </template>
                </el-table-column>
                <el-table-column label="RAG" width="96">
                  <template slot-scope="scope">
                    <el-tag v-if="ragTableLabel(scope.row)" size="mini" :type="ragTagType(scope.row.rag, scope.row.rag_reason)">
                      {{ ragTableLabel(scope.row) }}
                    </el-tag>
                    <span v-else>-</span>
                  </template>
                </el-table-column>
                <el-table-column prop="text" label="输入" min-width="150" show-overflow-tooltip></el-table-column>
                <el-table-column label="" width="76" align="right">
                  <template slot-scope="scope">
                    <el-button type="text" @click="openTraceDetail(scope.row)">详情</el-button>
                  </template>
                </el-table-column>
              </el-table>

              <div v-if="traceDetailVisible" class="inline-trace-detail" v-loading="traceDetailLoading">
                <div class="inline-detail-head">
                  <strong>轨迹详情</strong>
                  <el-button icon="el-icon-close" circle size="mini" @click="closeTraceDetail"></el-button>
                </div>
                <div v-if="traceDetail" class="trace-detail">
                  <div class="detail-grid">
                    <div>
                      <span>Trace ID</span>
                      <strong>{{ traceDetail.id }}</strong>
                    </div>
                    <div>
                      <span>时间</span>
                      <strong>{{ formatTime(traceDetail.created_at) }}</strong>
                    </div>
                    <div>
                      <span>设备</span>
                      <strong>{{ traceDetail.device_id || '-' }}</strong>
                    </div>
                    <div>
                      <span>命中节点</span>
                      <strong>{{ nodeLabel(traceDetail.matched_node) || '-' }}</strong>
                    </div>
                  </div>

                  <div class="detail-section">
                    <div class="section-title">输入</div>
                    <p>{{ traceDetail.text || '-' }}</p>
                  </div>
                  <div class="detail-section">
                    <div class="section-title">回答</div>
                    <p>{{ traceDetail.answer || '-' }}</p>
                  </div>
                  <div class="detail-section">
                    <div class="section-title">执行步骤</div>
                    <div class="trace-list detail-steps">
                      <div v-for="step in traceDetail.trace" :key="`${traceDetail.id}-${step.node_id}`" class="trace-row">
                        <span class="trace-dot" :class="`is-${step.status}`"></span>
                        <strong>{{ step.label }}</strong>
                        <em>{{ statusText(step.status) }}</em>
                        <small>{{ step.detail }}</small>
                        <div v-if="hasStepData(step)" class="trace-data">
                          <el-tag v-if="ragLabel(step.data)" size="mini" :type="ragTagType(step.data.rag, step.data.reason)">
                            {{ ragLabel(step.data) }}
                          </el-tag>
                          <el-tag v-if="step.data.knowledge_source" size="mini" type="info">
                            {{ sourceText(step.data.knowledge_source) }}
                          </el-tag>
                          <el-tag v-if="step.data.context_chars" size="mini" type="info">
                            上下文 {{ step.data.context_chars }} 字
                          </el-tag>
                          <span v-if="compactParams(step.data.extracted_params)" class="param-summary">
                            {{ compactParams(step.data.extracted_params) }}
                          </span>
                        </div>
                      </div>
                    </div>
                  </div>
                  <div class="detail-section">
                    <div class="section-title">Metadata</div>
                    <pre>{{ prettyJson(traceDetail.metadata) }}</pre>
                  </div>
                </div>
              </div>

              <div class="trace-pagination">
                <el-pagination
                  small
                  layout="total, prev, pager, next"
                  :total="traceTotal"
                  :page-size="tracePageSize"
                  :current-page.sync="tracePage"
                  @current-change="loadTraces(false)"
                ></el-pagination>
              </div>
            </el-tab-pane>

            <el-tab-pane label="LangGraph" name="langgraph">
              <div class="assessment">
                <h3>{{ assessment.title }}</h3>
                <p>{{ assessment.summary }}</p>
                <div class="assessment-block">
                  <strong>现在保持本地实现</strong>
                  <ul>
                    <li v-for="item in assessment.fit_now" :key="item">{{ item }}</li>
                  </ul>
                </div>
                <div class="assessment-block">
                  <strong>出现这些信号再迁移</strong>
                  <ul>
                    <li v-for="item in assessment.use_langgraph_when" :key="item">{{ item }}</li>
                  </ul>
                </div>
                <div class="assessment-block">
                  <strong>迁移路径</strong>
                  <ol>
                    <li v-for="item in assessment.migration_path" :key="item">{{ item }}</li>
                  </ol>
                </div>
              </div>
            </el-tab-pane>
          </el-tabs>
        </aside>
      </section>
    </main>

    <el-footer>
      <VersionFooter />
    </el-footer>

  </div>
</template>

<script>
import HeaderBar from "@/components/HeaderBar";
import VersionFooter from "@/components/VersionFooter.vue";
import escortAgentApi from "@/apis/module/escortAgent";

const emptyWorkflow = {
  routing_mode: "first_match",
  order: [],
  nodes: {},
  rules: {
    task_query_keywords: [],
    emergency_keywords: [],
    status_keywords: {},
  },
};

export default {
  name: "AgentWorkflow",
  components: {
    HeaderBar,
    VersionFooter,
  },
  data() {
    return {
      loading: false,
      saving: false,
      previewLoading: false,
      traceLoading: false,
      traceDetailLoading: false,
      activeTab: "nodes",
      activeNodeId: "",
      graph: { nodes: [], edges: [] },
      config: JSON.parse(JSON.stringify(emptyWorkflow)),
      statusOptions: [],
      assessment: {},
      validation: { ok: true, warnings: [] },
      previewResult: null,
      traceList: [],
      traceTotal: 0,
      tracePage: 1,
      tracePageSize: 20,
      traceDetailVisible: false,
      traceDetail: null,
      traceFilters: {
        device_id: "",
        matched_node: "",
        keyword: "",
        dry_run: "",
      },
      newTaskKeyword: "",
      newEmergencyKeyword: "",
      newStatusKeyword: "",
      newStatusValue: "depart",
      testForm: {
        device_id: "preview-device",
        text: "我已经出车",
        metadataText: "{}",
        execute: false,
      },
    };
  },
  computed: {
    orderedNodes() {
      const catalog = {};
      (this.graph.nodes || []).forEach((node) => {
        catalog[node.id] = node;
      });
      return (this.config.order || []).map((nodeId, index) => {
        const node = catalog[nodeId] || { id: nodeId, label: nodeId, kind: "node", description: "" };
        return {
          ...node,
          position: index + 1,
          enabled: this.nodeEnabled(nodeId),
          locked: Boolean(node.locked),
          phase: node.phase || "router",
        };
      });
    },
    nodeGroups() {
      const groups = [
        { key: "guard", title: "保护区", nodes: [] },
        { key: "router", title: "意图路由", nodes: [] },
        { key: "fallback", title: "兜底区", nodes: [] },
      ];
      this.orderedNodes.forEach((node) => {
        const group = groups.find((item) => item.key === node.phase) || groups[1];
        group.nodes.push(node);
      });
      return groups.filter((group) => group.nodes.length > 0);
    },
    activeNode() {
      return this.orderedNodes.find((node) => node.id === this.activeNodeId) || this.orderedNodes[0];
    },
    validationWarnings() {
      return this.validation && Array.isArray(this.validation.warnings) ? this.validation.warnings : [];
    },
    traceMap() {
      const map = {};
      if (!this.previewResult || !Array.isArray(this.previewResult.trace)) {
        return map;
      }
      this.previewResult.trace.forEach((step) => {
        map[step.node_id] = step;
      });
      return map;
    },
    statusKeywordRows() {
      const statusKeywords = this.config.rules.status_keywords || {};
      return Object.keys(statusKeywords).map((keyword) => ({
        keyword,
        status: statusKeywords[keyword],
      }));
    },
  },
  created() {
    this.loadWorkflow();
  },
  methods: {
    handleTabClick(tab) {
      if (tab.name === "traces") {
        this.loadTraces(false);
      }
    },
    loadWorkflow() {
      this.loading = true;
      escortAgentApi.getWorkflow(
        (res) => {
          this.applyWorkflowResponse(res);
          this.loading = false;
        },
        () => {
          this.loading = false;
          this.$message.error("获取本地 Agent 编排失败");
        }
      );
    },
    saveWorkflow() {
      this.saving = true;
      escortAgentApi.updateWorkflow(
        this.config,
        (res) => {
          this.applyWorkflowResponse(res);
          this.saving = false;
          this.$message.success("已保存");
        },
        () => {
          this.saving = false;
          this.$message.error("保存失败");
        }
      );
    },
    resetWorkflow() {
      this.$confirm("确定恢复默认编排吗？", "提示", {
        confirmButtonText: "确定",
        cancelButtonText: "取消",
        type: "warning",
      }).then(() => {
        escortAgentApi.resetWorkflow((res) => {
          this.applyWorkflowResponse(res);
          this.previewResult = null;
          this.$message.success("已重置");
        });
      });
    },
    applyWorkflowResponse(res) {
      const payload = res && res.data ? res.data.data : null;
      if (!payload) {
        return;
      }
      this.graph = payload.graph || { nodes: [], edges: [] };
      this.config = JSON.parse(JSON.stringify(payload.config || emptyWorkflow));
      this.statusOptions = payload.status_options || [];
      this.assessment = payload.langgraph_assessment || {};
      this.validation = payload.validation || { ok: true, warnings: [] };
      if (!this.activeNodeId && this.config.order.length > 0) {
        this.activeNodeId = this.config.order[0];
      }
      if (this.statusOptions.length > 0 && !this.newStatusValue) {
        this.newStatusValue = this.statusOptions[0].value;
      }
    },
    nodeEnabled(nodeId) {
      return Boolean(this.config.nodes[nodeId] && this.config.nodes[nodeId].enabled);
    },
    nodeClass(node) {
      const trace = this.traceMap[node.id];
      return {
        "is-disabled": !node.enabled,
        "is-active": this.activeNodeId === node.id,
        "trace-matched": trace && trace.status === "matched",
        "trace-skipped": trace && trace.status === "skipped",
        "trace-disabled": trace && trace.status === "disabled",
        "trace-blocked": trace && trace.status === "blocked",
      };
    },
    groupHint(groupKey) {
      const hints = {
        guard: "固定优先执行",
        router: "可调整，首个命中即停止",
        fallback: "固定最后兜底",
      };
      return hints[groupKey] || "";
    },
    fixedNodeText(node) {
      if (!node || !node.locked) {
        return "";
      }
      return node.phase === "fallback" ? "固定最后" : "固定优先";
    },
    canMoveNode(node, offset) {
      if (!node || node.locked || node.phase !== "router") {
        return false;
      }
      const movable = this.orderedNodes
        .filter((item) => item.phase === "router" && !item.locked)
        .map((item) => item.id);
      const current = movable.indexOf(node.id);
      const next = current + offset;
      return current >= 0 && next >= 0 && next < movable.length;
    },
    moveNode(nodeId, offset) {
      const node = this.orderedNodes.find((item) => item.id === nodeId);
      if (!this.canMoveNode(node, offset)) {
        return;
      }
      const movable = this.orderedNodes
        .filter((item) => item.phase === "router" && !item.locked)
        .map((item) => item.id);
      const current = movable.indexOf(node.id);
      const next = current + offset;
      const item = movable.splice(current, 1)[0];
      movable.splice(next, 0, item);
      const nextOrder = [];
      let movableIndex = 0;
      this.orderedNodes.forEach((orderedNode) => {
        if (orderedNode.phase === "router" && !orderedNode.locked) {
          nextOrder.push(movable[movableIndex++]);
        } else {
          nextOrder.push(orderedNode.id);
        }
      });
      this.config.order = nextOrder;
      this.activeNodeId = item;
    },
    removeKeyword(ruleName, index) {
      this.config.rules[ruleName].splice(index, 1);
    },
    addTaskKeyword() {
      this.addKeyword("task_query_keywords", this.newTaskKeyword);
      this.newTaskKeyword = "";
    },
    addEmergencyKeyword() {
      this.addKeyword("emergency_keywords", this.newEmergencyKeyword);
      this.newEmergencyKeyword = "";
    },
    addKeyword(ruleName, keyword) {
      const value = (keyword || "").trim();
      if (!value) {
        return;
      }
      if (!this.config.rules[ruleName].includes(value)) {
        this.config.rules[ruleName].push(value);
      }
    },
    updateStatusKeyword(keyword, status) {
      this.$set(this.config.rules.status_keywords, keyword, status);
    },
    removeStatusKeyword(keyword) {
      this.$delete(this.config.rules.status_keywords, keyword);
    },
    addStatusKeyword() {
      const keyword = (this.newStatusKeyword || "").trim();
      if (!keyword || !this.newStatusValue) {
        return;
      }
      this.$set(this.config.rules.status_keywords, keyword, this.newStatusValue);
      this.newStatusKeyword = "";
    },
    runPreview() {
      let metadata = {};
      try {
        metadata = JSON.parse(this.testForm.metadataText || "{}");
      } catch (error) {
        this.$message.error("Metadata 不是合法 JSON");
        return;
      }
      this.previewLoading = true;
      escortAgentApi.previewWorkflow(
        {
          device_id: this.testForm.device_id || "preview-device",
          text: this.testForm.text || "",
          metadata,
          messages: [{ role: "user", content: this.testForm.text || "" }],
          execute: this.testForm.execute,
        },
        (res) => {
          this.previewResult = res && res.data ? res.data.data : null;
          this.previewLoading = false;
          this.activeTab = "preview";
          if (this.previewResult && this.previewResult.matched_node) {
            this.activeNodeId = this.previewResult.matched_node;
          }
          this.loadTraces(true);
        },
        () => {
          this.previewLoading = false;
          this.$message.error("试运行失败");
        }
      );
    },
    setPreviewExample(text) {
      this.testForm.text = text;
    },
    statusText(status) {
      const names = {
        matched: "命中",
        skipped: "跳过",
        disabled: "关闭",
        blocked: "拦截",
        error: "异常",
      };
      return names[status] || status;
    },
    hasStepData(step) {
      const data = step && step.data;
      if (!data || typeof data !== "object") {
        return false;
      }
      return Boolean(
        data.rag !== undefined ||
          data.reason ||
          data.knowledge_source ||
          data.context_chars ||
          data.extracted_params
      );
    },
    ragLabel(data) {
      if (!data || data.rag === undefined || data.rag === null) {
        return "";
      }
      if (data.rag) {
        return "RAG生成";
      }
      const reason = this.reasonText(data.reason);
      return reason ? `RAG回退：${reason}` : "RAG回退";
    },
    ragTableLabel(row) {
      if (!row || row.rag === undefined || row.rag === null) {
        return "";
      }
      if (row.rag) {
        return "RAG";
      }
      return this.reasonText(row.rag_reason) || "回退";
    },
    ragTagType(rag, reason) {
      if (rag === true) {
        return "success";
      }
      if (reason === "empty_context") {
        return "warning";
      }
      if (rag === false) {
        return "info";
      }
      return "info";
    },
    reasonText(reason) {
      const names = {
        empty_context: "无上下文",
        llm_not_configured: "模型未配置",
        llm_unusable: "模型不可用",
      };
      return names[reason] || reason || "";
    },
    sourceText(source) {
      const names = {
        local_disposal_cards: "本地卡片",
        remote_knowledge_base: "远程知识库",
      };
      return names[source] || source;
    },
    compactParams(params) {
      if (!params || typeof params !== "object") {
        return "";
      }
      const labels = {
        query_type: "类型",
        event_type: "事件",
        un_number: "UN",
        cas_number: "CAS",
      };
      return Object.keys(labels)
        .filter((key) => params[key])
        .map((key) => `${labels[key]} ${params[key]}`)
        .join(" · ");
    },
    loadTraces(resetPage) {
      if (resetPage) {
        this.tracePage = 1;
      }
      const params = {
        limit: this.tracePageSize,
        offset: (this.tracePage - 1) * this.tracePageSize,
      };
      Object.keys(this.traceFilters).forEach((key) => {
        const value = this.traceFilters[key];
        if (value !== "" && value !== null && value !== undefined) {
          params[key] = value;
        }
      });
      this.traceLoading = true;
      escortAgentApi.getWorkflowTraces(
        params,
        (res) => {
          const payload = res && res.data ? res.data.data : {};
          this.traceList = payload.list || [];
          this.traceTotal = payload.total || 0;
          this.traceLoading = false;
        },
        () => {
          this.traceLoading = false;
          this.$message.error("轨迹查询失败");
        }
      );
    },
    openTraceDetail(row) {
      if (!row || !row.id) {
        return;
      }
      this.traceDetailVisible = true;
      this.traceDetailLoading = true;
      this.traceDetail = null;
      escortAgentApi.getWorkflowTrace(
        row.id,
        (res) => {
          this.traceDetail = res && res.data ? res.data.data : null;
          this.traceDetailLoading = false;
        },
        () => {
          this.traceDetailLoading = false;
          this.$message.error("轨迹详情获取失败");
        }
      );
    },
    closeTraceDetail() {
      this.traceDetailVisible = false;
      this.traceDetail = null;
      this.traceDetailLoading = false;
    },
    nodeLabel(nodeId) {
      const node = this.orderedNodes.find((item) => item.id === nodeId);
      return node ? node.label : nodeId;
    },
    formatTime(value) {
      if (!value) {
        return "-";
      }
      const date = new Date(value * 1000);
      const pad = (number) => String(number).padStart(2, "0");
      return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`;
    },
    prettyJson(value) {
      return JSON.stringify(value || {}, null, 2);
    },
  },
};
</script>

<style scoped>
.workflow-page {
  min-height: 100vh;
  background: #f5f7fb;
}

.workflow-shell {
  padding: 88px 28px 24px;
}

.workflow-toolbar {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  align-items: center;
  margin-bottom: 18px;
}

.page-title {
  margin: 0 0 8px;
  color: #1f2937;
  font-size: 24px;
  font-weight: 700;
}

.page-meta {
  display: flex;
  align-items: center;
  gap: 10px;
  color: #6b7280;
  font-size: 13px;
}

.toolbar-actions {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
}

.workflow-alert {
  margin-bottom: 16px;
}

.workflow-layout {
  display: grid;
  grid-template-columns: minmax(0, 1.4fr) minmax(420px, 0.9fr);
  gap: 20px;
  align-items: start;
}

.flow-panel,
.editor-panel {
  background: #ffffff;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  box-shadow: 0 12px 28px rgba(20, 35, 60, 0.06);
}

.flow-panel {
  padding: 22px;
  min-height: 620px;
}

.editor-panel {
  padding: 10px 18px 18px;
  min-height: 620px;
}

.panel-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 20px;
}

.panel-head h3 {
  margin: 0;
  color: #111827;
  font-size: 18px;
}

.panel-head span {
  color: #6b7280;
  font-size: 13px;
}

.flow-map {
  display: grid;
  grid-template-columns: minmax(210px, 0.8fr) minmax(280px, 1.4fr) minmax(210px, 0.8fr);
  gap: 14px;
  align-items: stretch;
  padding: 4px 0 18px;
}

.flow-stage {
  min-width: 0;
  padding: 14px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #f8fafc;
}

.stage-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 12px;
  color: #475569;
  font-size: 13px;
}

.stage-head strong {
  color: #111827;
  font-size: 15px;
}

.stage-nodes {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.flow-node {
  position: relative;
  width: 100%;
  min-height: 166px;
  border: 1px solid #d9e2ec;
  border-radius: 8px;
  background: #ffffff;
  color: #1f2937;
  text-align: left;
  padding: 18px 16px 44px;
  cursor: pointer;
  transition: border-color 0.18s ease, box-shadow 0.18s ease, transform 0.18s ease;
}

.flow-node:hover,
.flow-node.is-active {
  border-color: #2563eb;
  box-shadow: 0 10px 22px rgba(37, 99, 235, 0.14);
  transform: translateY(-2px);
}

.flow-node.is-disabled {
  background: #f8fafc;
  color: #9ca3af;
  border-style: dashed;
}

.flow-node.trace-matched {
  border-color: #16a34a;
  box-shadow: 0 10px 22px rgba(22, 163, 74, 0.14);
}

.flow-node.trace-skipped {
  border-color: #cbd5e1;
}

.flow-node.trace-disabled {
  border-color: #f59e0b;
}

.flow-node.trace-blocked {
  border-color: #dc2626;
  box-shadow: 0 10px 22px rgba(220, 38, 38, 0.12);
}

.node-index {
  display: inline-flex;
  width: 28px;
  height: 28px;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  background: #1f2937;
  color: #ffffff;
  font-size: 13px;
  font-weight: 700;
}

.node-kind {
  position: absolute;
  top: 18px;
  right: 14px;
  color: #64748b;
  font-size: 12px;
}

.flow-node strong {
  display: block;
  margin-top: 16px;
  font-size: 17px;
}

.flow-node small,
.flow-node em {
  display: block;
  margin-top: 10px;
  color: #64748b;
  font-size: 12px;
  line-height: 1.55;
  font-style: normal;
}

.flow-node em {
  color: #0f766e;
  min-height: 38px;
  max-height: 42px;
  overflow: hidden;
}

.trace-label {
  position: absolute;
  left: 14px;
  bottom: 12px;
  color: #2563eb;
  font-size: 12px;
}

.node-lock {
  position: absolute;
  right: 14px;
  bottom: 12px;
  color: #64748b;
  font-size: 12px;
}

.selected-node {
  margin-top: 16px;
  padding: 16px;
  border-radius: 8px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
}

.selected-node div {
  display: flex;
  justify-content: space-between;
  color: #111827;
  font-weight: 700;
}

.selected-node p {
  margin: 10px 0 0;
  color: #64748b;
}

.node-list {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.node-edit-group {
  padding: 12px;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  background: #f8fafc;
}

.node-edit-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  margin-bottom: 10px;
  color: #64748b;
  font-size: 12px;
}

.node-edit-head strong {
  color: #111827;
  font-size: 14px;
}

.node-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  min-height: 68px;
  padding: 12px;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  background: #ffffff;
  cursor: pointer;
}

.node-row + .node-row {
  margin-top: 8px;
}

.node-row.is-fixed {
  background: #ffffff;
}

.node-row.is-router {
  border-color: #dbeafe;
}

.node-row-main,
.node-row-actions {
  display: flex;
  align-items: center;
  gap: 10px;
}

.node-row-main {
  min-width: 0;
}

.node-row-actions {
  flex-shrink: 0;
}

.drag-index {
  width: 26px;
  height: 26px;
  border-radius: 50%;
  background: #eef2ff;
  color: #3730a3;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 12px;
  font-weight: 700;
}

.node-row strong,
.node-row small {
  display: block;
}

.node-row small {
  margin-top: 4px;
  color: #64748b;
}

.fixed-note {
  color: #94a3b8;
  font-size: 12px;
  white-space: nowrap;
}

.rule-section {
  padding: 14px 0 18px;
  border-bottom: 1px solid #e5e7eb;
}

.rule-section:last-child {
  border-bottom: 0;
}

.section-title {
  margin-bottom: 12px;
  color: #111827;
  font-weight: 700;
}

.tag-cloud {
  min-height: 42px;
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 10px;
}

.inline-editor {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 36px;
  gap: 8px;
}

.inline-editor.status-add {
  grid-template-columns: minmax(0, 1fr) 150px 36px;
  margin-top: 10px;
}

.status-table {
  border: 1px solid #edf2f7;
  border-radius: 8px;
}

.preview-form {
  padding-top: 8px;
}

.example-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin: -8px 0 16px;
}

.preview-actions {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.preview-result {
  margin-top: 18px;
}

.trace-filters {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 130px 92px minmax(0, 1fr) 74px;
  gap: 8px;
  align-items: center;
  padding: 8px 0 12px;
}

.trace-table {
  border: 1px solid #edf2f7;
  border-radius: 8px;
}

.trace-table ::v-deep .el-table__row {
  cursor: pointer;
}

.trace-pagination {
  display: flex;
  justify-content: flex-end;
  padding-top: 12px;
}

.inline-trace-detail {
  margin-top: 12px;
  padding: 14px;
  border: 1px solid #dbeafe;
  border-radius: 8px;
  background: #f8fbff;
}

.inline-detail-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 10px;
}

.inline-detail-head strong {
  color: #111827;
  font-size: 15px;
}

.answer-box {
  padding: 14px;
  border-radius: 8px;
  background: #ecfdf5;
  border: 1px solid #bbf7d0;
  color: #14532d;
  line-height: 1.6;
}

.trace-list {
  margin-top: 12px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.trace-row {
  display: grid;
  grid-template-columns: 12px 88px 42px minmax(0, 1fr);
  gap: 8px;
  align-items: center;
  padding: 10px;
  border-radius: 8px;
  background: #f8fafc;
}

.trace-dot {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background: #94a3b8;
}

.trace-dot.is-matched {
  background: #16a34a;
}

.trace-dot.is-disabled {
  background: #f59e0b;
}

.trace-dot.is-blocked {
  background: #dc2626;
}

.trace-row strong,
.trace-row em,
.trace-row small {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.trace-row em {
  color: #2563eb;
  font-style: normal;
}

.trace-row small {
  color: #64748b;
}

.trace-data {
  grid-column: 2 / -1;
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  flex-wrap: wrap;
}

.param-summary {
  min-width: 0;
  color: #475569;
  font-size: 12px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.trace-detail {
  padding: 0 20px 24px;
}

.inline-trace-detail .trace-detail {
  padding: 0;
}

.detail-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
  padding: 8px 0 16px;
}

.detail-grid div,
.detail-section {
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  background: #ffffff;
}

.detail-grid div {
  min-width: 0;
  padding: 12px;
}

.detail-grid span,
.detail-grid strong {
  display: block;
}

.detail-grid span {
  color: #64748b;
  font-size: 12px;
}

.detail-grid strong {
  margin-top: 6px;
  color: #111827;
  font-size: 13px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.detail-section {
  margin-top: 12px;
  padding: 14px;
}

.detail-section p {
  margin: 0;
  color: #374151;
  line-height: 1.65;
  word-break: break-word;
}

.detail-section pre {
  margin: 0;
  max-height: 220px;
  overflow: auto;
  color: #334155;
  font-size: 12px;
  line-height: 1.5;
  white-space: pre-wrap;
  word-break: break-word;
}

.detail-steps {
  margin-top: 0;
}

.trace-empty {
  padding: 40px 20px;
  color: #64748b;
  text-align: center;
}

.assessment {
  color: #1f2937;
  line-height: 1.65;
}

.assessment h3 {
  margin: 8px 0 10px;
  font-size: 18px;
}

.assessment p {
  margin: 0 0 14px;
  color: #4b5563;
}

.assessment-block {
  padding: 14px 0;
  border-top: 1px solid #e5e7eb;
}

.assessment-block strong {
  display: block;
  margin-bottom: 8px;
}

.assessment ul,
.assessment ol {
  margin: 0;
  padding-left: 20px;
}

.assessment li {
  margin: 5px 0;
}

@media (max-width: 1180px) {
  .workflow-layout {
    grid-template-columns: 1fr;
  }

  .flow-map {
    grid-template-columns: 1fr;
  }

  .editor-panel,
  .flow-panel {
    min-height: auto;
  }
}

@media (max-width: 720px) {
  .workflow-shell {
    padding: 78px 14px 18px;
  }

  .workflow-toolbar {
    align-items: flex-start;
    flex-direction: column;
  }

  .flow-node {
    min-height: 160px;
  }

  .inline-editor.status-add {
    grid-template-columns: minmax(0, 1fr);
  }

  .trace-filters {
    grid-template-columns: minmax(0, 1fr);
  }

  .trace-row {
    grid-template-columns: 12px minmax(0, 1fr);
  }

  .trace-row em,
  .trace-row small {
    grid-column: 2;
  }

  .detail-grid {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 900px) {
  .workflow-page {
    overflow-x: hidden;
  }

  .workflow-page ::v-deep .header {
    min-width: 0 !important;
    width: 100% !important;
  }

  .workflow-page ::v-deep .header-container {
    min-width: 0;
    width: 100%;
    overflow: hidden;
  }

  .workflow-page ::v-deep .header-left,
  .workflow-page ::v-deep .header-right {
    flex: 0 0 auto;
    min-width: 0;
  }

  .workflow-page ::v-deep .brand-img {
    display: none;
  }

  .workflow-page ::v-deep .header-center {
    position: static;
    flex: 1 1 auto;
    min-width: 0;
    margin: 0 8px;
    gap: 8px;
    overflow-x: auto;
    transform: none;
  }

  .workflow-page ::v-deep .header-center::-webkit-scrollbar {
    display: none;
  }

  .workflow-page ::v-deep .equipment-management {
    padding: 0 10px;
    gap: 5px;
    font-size: 13px;
  }

  .workflow-page ::v-deep .nav-text,
  .workflow-page ::v-deep .el-user-dropdown {
    max-width: 72px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
}
</style>
