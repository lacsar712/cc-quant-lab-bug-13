import { api } from "../api.js";

export const RiskPanel = {
  name: "RiskPanel",
  data() {
    return { alerts: [], overdue: [], scanning: false, lastScanned: 0 };
  },
  async mounted() {
    await this.load();
  },
  template: `
  <section>
    <h2>风控尺</h2>
    <div class="sim-bar">
      <button :disabled="scanning" @click="scan">扫描组合风险</button>
      <button :disabled="scanning" @click="loadTimeoutFixture">导入超时告警夹具</button>
      <span class="state-chip" :class="{ 'alert-warn': overdue.length > 0 }">
        真逾期 {{ overdue.length }}
      </span>
    </div>
    <h3>真逾期集（扫描只读此集）</h3>
    <table class="data-table" style="margin-top:0.5rem">
      <thead><tr><th>ID</th><th>级别</th><th>类别</th><th>摘要</th><th>态</th><th>时间</th></tr></thead>
      <tbody>
        <tr v-for="a in overdue" :key="'o'+a.id">
          <td class="num">{{ a.id }}</td>
          <td :class="{ 'alert-warn': a.级别==='拦截' }">{{ a.级别 }}</td>
          <td>{{ a.类别 }}</td>
          <td>{{ a.摘要 }}</td>
          <td class="alert-warn">{{ a.态 }}</td>
          <td>{{ a.产生时间 }}</td>
        </tr>
        <tr v-if="!overdue.length"><td colspan="6">无真逾期</td></tr>
      </tbody>
    </table>
    <h3 style="margin-top:1rem">开放告警（待处置 / 超时）</h3>
    <table class="data-table" style="margin-top:0.5rem">
      <thead><tr><th>级别</th><th>类别</th><th>摘要</th><th>态</th><th>时间</th><th></th></tr></thead>
      <tbody>
        <tr v-for="a in alerts" :key="a.id">
          <td :class="{ 'alert-warn': a.级别==='拦截' }">{{ a.级别 }}</td>
          <td>{{ a.类别 }}</td>
          <td>{{ a.摘要 }}</td>
          <td :class="{ 'alert-warn': a.态==='超时' }">{{ a.态 }}</td>
          <td>{{ a.产生时间 }}</td>
          <td><button @click="dismiss(a.id)">处置</button></td>
        </tr>
        <tr v-if="!alerts.length"><td colspan="6">暂无开放告警</td></tr>
      </tbody>
    </table>
  </section>
  `,
  methods: {
    async load() {
      const [open, over] = await Promise.all([api.alerts(), api.overdueAlerts()]);
      this.alerts = open.items || [];
      this.overdue = over.items || [];
    },
    async dismiss(id) {
      await api.dismissAlert(id);
      await this.load();
    },
    async scan() {
      this.scanning = true;
      try {
        const res = await api.riskScan();
        this.lastScanned = (res.overdue || []).length;
        await this.load();
      } finally {
        this.scanning = false;
      }
    },
    async loadTimeoutFixture() {
      this.scanning = true;
      try {
        await api.loadTimeoutFixture();
        await this.load();
      } finally {
        this.scanning = false;
      }
    },
  },
};
