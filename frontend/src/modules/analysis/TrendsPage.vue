<script setup lang="ts">
import { useActiveSnapshotId } from '@/shared/snapshots'

import FamilyCharts from './FamilyCharts.vue'
import SnapshotTrends from './SnapshotTrends.vue'

const snapshotId = useActiveSnapshotId()
</script>

<template>
  <section>
    <header class="page-head">
      <h1>Family Trends</h1>
    </header>
    <template v-if="snapshotId">
      <SnapshotTrends :snapshot-id="snapshotId" />
      <FamilyCharts :snapshot="snapshotId" />
    </template>
    <p v-else class="muted">No snapshots available.</p>
  </section>
</template>
