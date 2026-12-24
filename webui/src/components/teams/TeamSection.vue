<script setup lang="ts">
// A titled list of rows on a team's page, with one action beside the title.
defineProps<{
  /** The id of the title, which takes the focus when a row is gone. */
  headingId: string
  title: string
  /** How many kits the section is about. */
  count: number
  /** One sentence below the title. */
  note: string
}>()
defineSlots<{
  /** The button beside the title. */
  action(): unknown
  /** The rows, each a `TeamRow`. */
  default(): unknown
}>()
</script>

<template>
  <section :aria-labelledby="headingId">
    <div class="d-flex align-center flex-wrap gc-3">
      <h2 :id="headingId" tabindex="-1">
        {{ title }}
        <span class="count text-medium-emphasis">{{ count }}</span>
      </h2>
      <v-spacer />
      <slot name="action" />
    </div>
    <p class="text-medium-emphasis">{{ note }}</p>
    <ul>
      <slot />
    </ul>
  </section>
</template>

<style scoped>
.count {
  margin-left: 6px;
  font-size: 14px;
  font-weight: 400;
}

ul {
  list-style: none;
  margin: 4px 0 0;
  padding: 0;
}
</style>
