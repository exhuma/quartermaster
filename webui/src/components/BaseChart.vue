<script setup lang="ts">
// An ECharts chart that fills its container's width and uses the theme's font.
import type { EChartsOption } from 'echarts'
import { computed } from 'vue'
import { useTheme } from 'vuetify'
import VChart from 'vue-echarts'

import '@/plugins/echarts'

const props = withDefaults(
  defineProps<{
    /** What to draw; colours included. */
    option: EChartsOption
    /** Height in pixels, axis labels included. */
    height?: number
  }>(),
  { height: 220 }
)

const theme = useTheme()
const themed = computed<EChartsOption>(() => ({
  textStyle: {
    fontFamily: String(theme.current.value.variables['font-body']),
  },
  ...props.option,
}))
</script>

<template>
  <v-chart :option="themed" autoresize :style="{ height: `${height}px` }" />
</template>
