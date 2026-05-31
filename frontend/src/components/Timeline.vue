<template>
  <div class="timeline-container">
    <div v-if="!detections || detections.length === 0" class="empty-state">
      <el-empty description="暂无检测数据" />
    </div>

    <div v-else class="timeline">
      <div class="timeline-header">
        <span class="timeline-title">检测时间轴</span>
        <span class="timeline-count">共 {{ detections.length }} 条记录</span>
      </div>

      <el-scrollbar height="500px">
        <div class="timeline-list">
          <div
            v-for="(detection, index) in detections"
            :key="index"
            class="timeline-item"
            :class="{ active: selectedIndex === index }"
            @click="selectItem(index)"
          >
            <div class="timeline-dot" />
            <div class="timeline-content">
              <div class="timeline-time">{{ formatTime(detection.timestamp) }}</div>
              <div class="timeline-name">
                <el-tag :type="getFaceTagType(detection.face_id)" size="small">
                  {{ detection.face_name }}
                </el-tag>
              </div>
              <div class="timeline-confidence">
                置信度: {{ (detection.confidence * 100).toFixed(1) }}%
              </div>
            </div>
          </div>
        </div>
      </el-scrollbar>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import type { FaceDetection } from '@/types'

const props = defineProps<{
  detections: FaceDetection[]
}>()

const emit = defineEmits<{
  (e: 'select', index: number, detection: FaceDetection): void
}>()

const selectedIndex = ref<number>(-1)

function formatTime(seconds: number): string {
  const mins = Math.floor(seconds / 60)
  const secs = Math.floor(seconds % 60)
  return `${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`
}

function getFaceTagType(faceId: string): 'primary' | 'success' | 'warning' | 'danger' | 'info' {
  const types: Array<'primary' | 'success' | 'warning' | 'danger' | 'info'> = [
    'primary', 'success', 'warning', 'danger', 'info'
  ]
  const index = faceId.charCodeAt(0) % types.length
  return types[index]
}

function selectItem(index: number) {
  selectedIndex.value = index
  emit('select', index, props.detections[index])
}
</script>

<style scoped>
.timeline-container {
  width: 100%;
}

.timeline {
  background-color: var(--color-bg-primary);
  border-radius: var(--radius-large);
  padding: var(--spacing-lg);
  box-shadow: var(--shadow-light);
}

.timeline-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: var(--spacing-md);
  padding-bottom: var(--spacing-md);
  border-bottom: 1px solid var(--color-border-lighter);
}

.timeline-title {
  font-size: var(--font-size-medium);
  font-weight: 600;
  color: var(--color-text-primary);
}

.timeline-count {
  font-size: var(--font-size-small);
  color: var(--color-text-secondary);
}

.timeline-list {
  padding: var(--spacing-sm) 0;
}

.timeline-item {
  display: flex;
  align-items: flex-start;
  padding: var(--spacing-md);
  margin-bottom: var(--spacing-sm);
  cursor: pointer;
  border-radius: var(--radius-base);
  transition: background-color 0.2s;
}

.timeline-item:hover {
  background-color: var(--color-border-extra-light);
}

.timeline-item.active {
  background-color: #ecf5ff;
}

.timeline-dot {
  width: 12px;
  height: 12px;
  border-radius: 50%;
  background-color: var(--color-primary);
  margin-right: var(--spacing-md);
  margin-top: 4px;
  flex-shrink: 0;
}

.timeline-content {
  flex: 1;
}

.timeline-time {
  font-size: var(--font-size-base);
  font-weight: 500;
  color: var(--color-text-primary);
  margin-bottom: var(--spacing-xs);
}

.timeline-name {
  margin-bottom: var(--spacing-xs);
}

.timeline-confidence {
  font-size: var(--font-size-small);
  color: var(--color-text-secondary);
}

.empty-state {
  padding: var(--spacing-xl);
}
</style>
