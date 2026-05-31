<template>
  <div class="stats-chart">
    <div class="chart-row">
      <div class="chart-card">
        <h4 class="chart-title">人脸检测分布</h4>
        <div ref="pieChartRef" class="chart-container" />
      </div>
      <div class="chart-card">
        <h4 class="chart-title">检测时间分布</h4>
        <div ref="lineChartRef" class="chart-container" />
      </div>
    </div>

    <div class="chart-row">
      <div class="chart-card full-width">
        <h4 class="chart-title">检测置信度分布</h4>
        <div ref="barChartRef" class="chart-container" />
      </div>
    </div>

    <div class="stats-cards">
      <el-row :gutter="20">
        <el-col :span="8">
          <div class="stat-card">
            <div class="stat-value">{{ stats?.total_detections || 0 }}</div>
            <div class="stat-label">总检测次数</div>
          </div>
        </el-col>
        <el-col :span="8">
          <div class="stat-card">
            <div class="stat-value">{{ stats?.unique_faces || 0 }}</div>
            <div class="stat-label">不同人脸数</div>
          </div>
        </el-col>
        <el-col :span="8">
          <div class="stat-card">
            <div class="stat-value">{{ formatDuration(stats?.duration || 0) }}</div>
            <div class="stat-label">视频时长</div>
          </div>
        </el-col>
      </el-row>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, watch, onUnmounted } from 'vue'
import * as echarts from 'echarts'
import type { AnalysisStats } from '@/types'

const props = defineProps<{
  stats: AnalysisStats | null
}>()

const pieChartRef = ref<HTMLDivElement | null>(null)
const lineChartRef = ref<HTMLDivElement | null>(null)
const barChartRef = ref<HTMLDivElement | null>(null)

let pieChart: echarts.ECharts | null = null
let lineChart: echarts.ECharts | null = null
let barChart: echarts.ECharts | null = null

// 图表颜色
const colors = ['#409eff', '#67c23a', '#e6a23c', '#f56c6c', '#909399', '#536dfe', '#ff9800', '#4caf50']

onMounted(() => {
  initCharts()
  window.addEventListener('resize', handleResize)
})

onUnmounted(() => {
  window.removeEventListener('resize', handleResize)
  pieChart?.dispose()
  lineChart?.dispose()
  barChart?.dispose()
})

watch(() => props.stats, () => {
  updateCharts()
}, { deep: true })

function initCharts() {
  if (pieChartRef.value) {
    pieChart = echarts.init(pieChartRef.value)
  }
  if (lineChartRef.value) {
    lineChart = echarts.init(lineChartRef.value)
  }
  if (barChartRef.value) {
    barChart = echarts.init(barChartRef.value)
  }
  updateCharts()
}

function updateCharts() {
  if (!props.stats) return

  // 更新饼图 - 人脸分布
  if (pieChart) {
    const pieData = Object.entries(props.stats.face_distribution).map(([name, value]) => ({
      name,
      value
    }))

    pieChart.setOption({
      tooltip: {
        trigger: 'item',
        formatter: '{b}: {c} ({d}%)'
      },
      legend: {
        orient: 'vertical',
        right: '5%',
        top: 'center'
      },
      series: [{
        type: 'pie',
        radius: ['40%', '70%'],
        center: ['40%', '50%'],
        avoidLabelOverlap: false,
        itemStyle: {
          borderRadius: 10,
          borderColor: '#fff',
          borderWidth: 2
        },
        label: {
          show: false,
          position: 'center'
        },
        emphasis: {
          label: {
            show: true,
            fontSize: 20,
            fontWeight: 'bold'
          }
        },
        labelLine: {
          show: false
        },
        data: pieData,
        color: colors
      }]
    })
  }

  // 更新折线图 - 时间分布
  if (lineChart && props.stats.timeline_data.length > 0) {
    const timelineData = props.stats.timeline_data.sort((a, b) => a.timestamp - b.timestamp)

    lineChart.setOption({
      tooltip: {
        trigger: 'axis',
        formatter: (params: any) => {
          const data = params[0]
          return `时间: ${formatTime(data.name)}<br/>检测次数: ${data.value}`
        }
      },
      xAxis: {
        type: 'category',
        data: timelineData.map(d => d.timestamp),
        axisLabel: {
          formatter: (value: number) => formatTime(value)
        }
      },
      yAxis: {
        type: 'value',
        minInterval: 1
      },
      series: [{
        data: timelineData.map(d => d.count),
        type: 'line',
        smooth: true,
        areaStyle: {
          opacity: 0.3
        },
        itemStyle: {
          color: '#409eff'
        }
      }],
      grid: {
        left: '3%',
        right: '4%',
        bottom: '3%',
        containLabel: true
      }
    })
  }

  // 更新柱状图 - 置信度分布
  if (barChart) {
    const confidenceBuckets = [0, 0, 0, 0, 0] // 0-20%, 20-40%, 40-60%, 60-80%, 80-100%
    // 这里需要实际的检测数据，暂时使用示例数据

    barChart.setOption({
      tooltip: {
        trigger: 'axis'
      },
      xAxis: {
        type: 'category',
        data: ['0-20%', '20-40%', '40-60%', '60-80%', '80-100%']
      },
      yAxis: {
        type: 'value',
        minInterval: 1
      },
      series: [{
        data: confidenceBuckets,
        type: 'bar',
        barWidth: '40%',
        itemStyle: {
          color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
            { offset: 0, color: '#409eff' },
            { offset: 1, color: '#79bbff' }
          ]),
          borderRadius: [4, 4, 0, 0]
        }
      }],
      grid: {
        left: '3%',
        right: '4%',
        bottom: '3%',
        containLabel: true
      }
    })
  }
}

function formatTime(seconds: number): string {
  const mins = Math.floor(seconds / 60)
  const secs = Math.floor(seconds % 60)
  return `${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`
}

function formatDuration(seconds: number): string {
  if (seconds < 60) return `${seconds}秒`
  if (seconds < 3600) return `${Math.floor(seconds / 60)}分${seconds % 60}秒`
  return `${Math.floor(seconds / 3600)}时${Math.floor((seconds % 3600) / 60)}分`
}

function handleResize() {
  pieChart?.resize()
  lineChart?.resize()
  barChart?.resize()
}
</script>

<style scoped>
.stats-chart {
  width: 100%;
}

.chart-row {
  display: flex;
  gap: var(--spacing-lg);
  margin-bottom: var(--spacing-lg);
}

.chart-card {
  flex: 1;
  background-color: var(--color-bg-primary);
  border-radius: var(--radius-large);
  padding: var(--spacing-lg);
  box-shadow: var(--shadow-light);
}

.chart-card.full-width {
  flex: 100%;
}

.chart-title {
  font-size: var(--font-size-medium);
  font-weight: 600;
  color: var(--color-text-primary);
  margin-bottom: var(--spacing-md);
}

.chart-container {
  width: 100%;
  height: 300px;
}

.stats-cards {
  margin-top: var(--spacing-lg);
}

.stat-card {
  background-color: var(--color-bg-primary);
  border-radius: var(--radius-large);
  padding: var(--spacing-xl);
  text-align: center;
  box-shadow: var(--shadow-light);
}

.stat-value {
  font-size: 36px;
  font-weight: 700;
  color: var(--color-primary);
  line-height: 1.2;
}

.stat-label {
  font-size: var(--font-size-base);
  color: var(--color-text-secondary);
  margin-top: var(--spacing-sm);
}
</style>
