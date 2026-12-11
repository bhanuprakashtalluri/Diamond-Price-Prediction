# Performance investigation and scaling

[Interview guide](interview-guide.md) | [Documentation](../README.md)

## PERFORMANCE & SCALING

### Optimization Strategies

#### Q: Where are the performance bottlenecks?

**A: Bottleneck Analysis**

| Area | Current behavior | Potential improvement |
|------|------------------|-----------------------|
| Model loading | Each prediction loads/deserializes the active pipeline | Benchmark a cache invalidated by model version |
| CSV memory | The upload is decoded and accumulated before DataFrame cleaning | Measure peak memory; consider incremental parsing if needed |
| Queries | Relevant indexes exist; history/dashboard lists are bounded | Profile aggregate queries and inspect query plans |
| Training | Upload requests train synchronously while holding a write lock | Queue training with explicit publication and failure handling |
| Currency lookup | Hourly in-process cache; an uncached request can wait for the external service | Measure lookup latency and make fallback status visible |

These are investigation areas, not measured bottlenecks or speedup guarantees.
Moving work to a queue changes the API/UI contract; it is not just an async decorator.

---

### Measurement & Profiling

#### Q: How would you measure and improve performance?

**A: Performance Optimization Workflow**

```
Step 1: MEASURE (Don't optimize blindly!)
├─ Use Python's cProfile or another profiler
├─ Time each function
├─ Find actual bottleneck (not guessed)
└─ Measure: Throughput, Latency, Memory

Step 2: IDENTIFY HOTSPOTS
├─ Which function takes longest?
├─ Which uses most memory?
├─ Which is called most often?
└─ Sort by impact

Step 3: OPTIMIZE
├─ Easiest wins first (caching, indexing)
├─ Bigger refactors second (async, architecture)
└─ Never optimize prematurely

Step 4: MEASURE AGAIN
├─ Confirm improvement
├─ Measure regression risk
└─ Document changes
```

**Example: Profiling Prediction**
```python
import cProfile
import pstats

# Profile function
cProfile.run('model.predict(data)', 'output.prof')

# Analyze results
p = pstats.Stats('output.prof')
p.sort_stats('cumulative').print_stats(10)

# Illustrative output, not a benchmark of this application:
#    ncalls  tottime  cumtime
# 1     0.001   0.001   preprocessing.transform()
# 1     0.045   0.045   model.predict()
# 1     0.001   0.001   database.insert()

# Investigate the model call before optimizing the smaller preprocessing cost.
```
