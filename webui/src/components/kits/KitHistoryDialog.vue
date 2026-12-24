<script setup lang="ts">
// What changed between versions, who still uses which, and the changelog.
import { computed, onMounted, ref, watch } from 'vue'
import { useTheme } from 'vuetify'

import { errorMessage } from '@/api'
import BaseChart from '@/components/BaseChart.vue'
import ChartCard from '@/components/ChartCard.vue'
import MarkdownView from '@/components/MarkdownView.vue'
import { useKitEditor } from '@/composables/useKitEditor'
import { useKitMetrics } from '@/composables/useKitMetrics'
import type { KitDetail, VersionCompare } from '@/types/kit'
import { versionAdoptionOption } from '@/views/metricsCharts'

const props = defineProps<{
  /** The address of the kit: its name, or `team/name`. */
  name: string
  detail: KitDetail
}>()
const open = defineModel<boolean>({ required: true })

const { versions } = props.detail
const { name } = props
const api = useKitEditor(name)
const { adoption, fetchAdoption } = useKitMetrics()
const theme = useTheme()

const changelog = ref('')
const from = ref(versions[0])
const to = ref(versions[versions.length - 1])
const comparison = ref<VersionCompare | null>(null)
const error = ref('')

const chart = computed(
  () =>
    adoption.value &&
    versionAdoptionOption(
      adoption.value,
      theme.current.value.colors as unknown as Record<string, string>,
      '1d'
    )
)

async function attempt(work: () => Promise<unknown>): Promise<void> {
  error.value = ''
  try {
    await work()
  } catch (err) {
    error.value = errorMessage(err)
  }
}

onMounted(() =>
  attempt(async () => {
    changelog.value = (await api.getChangelog()).changelog
    if (versions.length > 1) await fetchAdoption(name)
  })
)

watch(
  [from, to],
  () =>
    attempt(async () => {
      if (versions.length > 1) {
        comparison.value = await api.compareVersions(from.value, to.value)
      }
    }),
  { immediate: true }
)
</script>

<template>
  <v-dialog v-model="open" max-width="820" scrollable>
    <v-card :title="`Versions and changes of ${name}`">
      <v-card-text class="d-flex flex-column ga-6">
        <v-alert v-if="error" type="error" :text="error" />
        <template v-if="versions.length > 1">
          <section>
            <div class="d-flex ga-3 mb-3 pt-2">
              <v-select v-model="from" :items="versions" label="From" />
              <v-select v-model="to" :items="versions" label="To" />
            </div>
            <v-alert
              v-if="comparison?.user_facing_warning"
              type="warning"
              class="mb-2"
              text="Some of these changes may affect end users."
            />
            <div v-for="c in comparison?.changes" :key="c.version">
              <h3 class="text-title-small">{{ c.version }}</h3>
              <MarkdownView :source="c.summary" />
            </div>
          </section>
          <ChartCard
            title="Use of each version, last 30 days"
            help="How often agents got each version per day. An old version that stays in use is pinned somewhere."
            :empty="!adoption?.buckets.length"
          >
            <BaseChart v-if="chart" :option="chart" :height="220" />
          </ChartCard>
        </template>
        <section>
          <MarkdownView v-if="changelog" :source="changelog" />
          <p v-else class="text-medium-emphasis">This kit has no changelog.</p>
        </section>
      </v-card-text>
      <v-card-actions>
        <v-spacer />
        <v-btn @click="open = false">Close</v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>
