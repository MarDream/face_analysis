<template>
  <div class="app-container">
    <!-- 侧边导航栏 -->
    <el-aside width="200px" class="app-sidebar">
      <div class="logo">
        <h2>人脸分析平台</h2>
      </div>
      <el-menu
        :default-active="currentRoute"
        router
        class="sidebar-menu"
        background-color="#304156"
        text-color="#bfcbd9"
        active-text-color="#409eff"
      >
        <el-menu-item index="/register">
          <el-icon><User /></el-icon>
          <template #title>人脸注册</template>
        </el-menu-item>
        <el-menu-item index="/face-management">
          <el-icon><Avatar /></el-icon>
          <template #title>人脸管理</template>
        </el-menu-item>
        <el-menu-item index="/analysis">
          <el-icon><VideoCamera /></el-icon>
          <template #title>视频分析</template>
        </el-menu-item>
        <el-menu-item index="/tasks">
          <el-icon><List /></el-icon>
          <template #title>任务列表</template>
        </el-menu-item>
      </el-menu>
    </el-aside>

    <!-- 主内容区 -->
    <el-container class="main-container">
      <el-header class="app-header">
        <span class="page-title">{{ pageTitle }}</span>
        <el-button type="primary" @click="refreshData">
          <el-icon><Refresh /></el-icon>
          刷新
        </el-button>
      </el-header>

      <el-main class="app-main">
        <router-view v-slot="{ Component }">
          <transition name="fade" mode="out-in">
            <component :is="Component" />
          </transition>
        </router-view>
      </el-main>
    </el-container>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { useAppStore } from '@/stores/app'

const route = useRoute()
const store = useAppStore()

const currentRoute = computed(() => route.path)
const pageTitle = computed(() => (route.meta.title as string) || '人脸分析平台')

function refreshData() {
  if (route.path === '/register') {
    store.fetchFaces()
  } else if (route.path === '/tasks') {
    store.fetchTasks()
  }
}
</script>

<style scoped>
.app-container {
  display: flex;
  height: 100vh;
  width: 100%;
}

.app-sidebar {
  background-color: #304156;
  box-shadow: 2px 0 6px rgba(0, 21, 41, 0.35);
  overflow-y: auto;
}

.logo {
  height: 60px;
  display: flex;
  align-items: center;
  justify-content: center;
  background-color: #263445;
}

.logo h2 {
  color: #fff;
  font-size: 16px;
  margin: 0;
  white-space: nowrap;
}

.sidebar-menu {
  border-right: none;
}

.main-container {
  flex: 1;
  display: flex;
  flex-direction: column;
  background-color: #f0f2f5;
}

.app-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  background-color: #fff;
  box-shadow: 0 1px 2px rgba(0, 21, 41, 0.06);
  padding: 0 16px;
  height: 52px;
}

.page-title {
  font-size: 18px;
  font-weight: 600;
  color: #303133;
}

.app-main {
  flex: 1;
  padding: 12px 16px;
  overflow-y: auto;
}

/* 路由切换动画 */
.fade-enter-active,
.fade-leave-active {
  transition: opacity 0.3s ease;
}

.fade-enter-from,
.fade-leave-to {
  opacity: 0;
}
</style>
