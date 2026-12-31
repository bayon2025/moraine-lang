#include <pthread.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
struct job {
    uint32_t (*worker)(uint32_t);
    uint32_t input, result;
};
static void *run_job(void *context) {
    struct job *job=context;
    job->result=job->worker(job->input);
    return NULL;
}
int32_t moraine_task_parallel2(uint32_t (*worker)(uint32_t), uint32_t a, uint32_t b, uint64_t *out) {
    struct job left={worker,a,0}, right={worker,b,0};
    pthread_t first,second;
    if (pthread_create(&first,NULL,run_job,&left)) return 1;
    if (pthread_create(&second,NULL,run_job,&right)) {
        if (pthread_join(first,NULL)) abort(); /* cannot safely return while stack is in use */
        return 2;
    }
    if (pthread_join(first,NULL)) abort();
    if (pthread_join(second,NULL)) abort();
    *out=(uint64_t)left.result | (uint64_t)right.result<<32;
    return 0;
}


/* A synchronous, bounded group. Each thread observes scalar inputs and
 * writes a disjoint scratch range. Caller-visible results are committed
 * only once every created thread has joined successfully. */
enum { GROUP_MAX_TASKS=4096, GROUP_MAX_THREADS=8 };
struct group_job {
    uint32_t (*worker)(uint32_t);
    const uint32_t *input;
    uint32_t *scratch;
    uint32_t first,last;
};
static void *run_group_job(void *context) {
    struct group_job *job=context;
    for(uint32_t i=job->first;i<job->last;i++)
        job->scratch[i]=job->worker(job->input[i]);
    return NULL;
}
int32_t moraine_task_parallel_map(uint32_t (*worker)(uint32_t),
                                const uint32_t *input,uint32_t count,
                                uint32_t *output,uint32_t out_count,
                                uint32_t requested) {
    if(count!=out_count || count>GROUP_MAX_TASKS || (count && (!input || !output)))return 1;
    if(!requested || requested>GROUP_MAX_THREADS)return 2;
    if(!count)return 0;
    uint32_t scratch[GROUP_MAX_TASKS];
    pthread_t threads[GROUP_MAX_THREADS];
    struct group_job jobs[GROUP_MAX_THREADS];
    uint32_t n=requested<count?requested:count, started=0;
    for(uint32_t i=0;i<n;i++) {
        jobs[i]=(struct group_job){worker,input,scratch,count*i/n,count*(i+1)/n};
        if(pthread_create(&threads[i],NULL,run_group_job,&jobs[i]))break;
        ++started;
    }
    for(uint32_t i=0;i<started;i++)
        if(pthread_join(threads[i],NULL))abort(); /* stack cannot escape */
    if(started!=n)return 3;
    memcpy(output,scratch,(size_t)count*sizeof *output);
    return 0;
}

/* A closed, bounded work channel. A cancelled batch never publishes scratch. */
struct work_channel {
    pthread_mutex_t lock;
    uint32_t (*worker)(uint32_t);
    const uint32_t *input;
    uint32_t *scratch;
    uint32_t next,count,sentinel;
    int cancelled;
};
static void *receive_work(void *arg) {
    struct work_channel *q=arg;
    for (;;) {
        pthread_mutex_lock(&q->lock);
        if (q->cancelled || q->next==q->count) {
            pthread_mutex_unlock(&q->lock);
            return NULL;
        }
        uint32_t index=q->next++;
        pthread_mutex_unlock(&q->lock);
        uint32_t result=q->worker(q->input[index]);
        if (result==q->sentinel) {
            pthread_mutex_lock(&q->lock);
            q->cancelled=1;
            pthread_mutex_unlock(&q->lock);
            return NULL;
        }
        q->scratch[index]=result;
    }
}
int32_t moraine_task_parallel_until(uint32_t (*worker)(uint32_t),
        const uint32_t *input,uint32_t count,uint32_t *output,uint32_t out_count,
        uint32_t requested,uint32_t sentinel) {
    if (count!=out_count || count>GROUP_MAX_TASKS || (count && (!input || !output))) return 1;
    if (!requested || requested>GROUP_MAX_THREADS) return 2;
    if (!count) return 0;
    uint32_t scratch[GROUP_MAX_TASKS];
    struct work_channel q={.worker=worker,.input=input,.scratch=scratch,.count=count,.sentinel=sentinel};
    if (pthread_mutex_init(&q.lock,NULL)) return 3;
    pthread_t threads[GROUP_MAX_THREADS];
    uint32_t n=requested<count?requested:count, started=0;
    while (started<n && !pthread_create(&threads[started],NULL,receive_work,&q)) started++;
    for (uint32_t i=0;i<started;i++) if (pthread_join(threads[i],NULL)) abort();
    pthread_mutex_destroy(&q.lock);
    if (started!=n) return 3;
    if (q.cancelled) return 4;
    memcpy(output,scratch,count*sizeof *output);
    return 0;
}
