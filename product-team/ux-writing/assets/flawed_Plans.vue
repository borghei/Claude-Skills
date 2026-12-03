<template>
  <section>
    <h1>Choose A Plan</h1>
    <input type="number" placeholder="Seats">
    <button class="btn">Go</button>
    <div class="empty-state">
      <p>No plans match your filter.</p>
    </div>
    <p class="error">Wrong number of seats</p>
  </section>
</template>

<script>
export default { methods: { fail() { this.$toast.error("Payment failed"); } } }
</script>
