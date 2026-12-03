<template>
  <section>
    <h1>Choose a plan</h1>
    <label for="seats">Seats</label>
    <input id="seats" type="number" placeholder="5">
    <button class="btn">Start free trial</button>
    <div class="empty-state">
      <p>No plans match your filter.</p>
      <button @click="reset">Clear filter</button>
    </div>
  </section>
</template>

<script>
export default { methods: { reset() {} } }
</script>
