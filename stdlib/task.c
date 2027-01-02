#include <pthread.h>
#include <errno.h>
#include <time.h>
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

/* One producer thread and the calling consumer share a bounded FIFO.
 * Both run exactly count steps, so neither needs a reserved sentinel. */
struct pipe_job {
    pthread_mutex_t lock;
    pthread_cond_t readable, writable;
    uint32_t (*produce)(uint32_t);
    const uint32_t *input;
    uint32_t count, capacity, used;
    uint32_t slots[GROUP_MAX_TASKS];
};
static void *produce_items(void *arg) {
    struct pipe_job *q=arg;
    for(uint32_t i=0;i<q->count;i++) {
        uint32_t item=q->produce(q->input[i]);
        pthread_mutex_lock(&q->lock);
        while(q->used==q->capacity)pthread_cond_wait(&q->writable,&q->lock);
        q->slots[i%q->capacity]=item;
        ++q->used;
        pthread_cond_signal(&q->readable);
        pthread_mutex_unlock(&q->lock);
    }
    return NULL;
}
int32_t moraine_task_parallel_pipe(uint32_t (*produce)(uint32_t),
                                uint32_t (*consume)(uint32_t),
                                const uint32_t *input,uint32_t count,
                                uint32_t *output,uint32_t out_count,
                                uint32_t capacity) {
    if(count!=out_count || count>GROUP_MAX_TASKS || (count && (!input || !output)))return 1;
    if(!capacity || capacity>GROUP_MAX_TASKS)return 2;
    if(!count)return 0;
    struct pipe_job q={.produce=produce,.input=input,.count=count,.capacity=capacity};
    uint32_t scratch[GROUP_MAX_TASKS];
    int32_t status=3;
    pthread_t thread;
    if(pthread_mutex_init(&q.lock,NULL))return status;
    if(pthread_cond_init(&q.readable,NULL))goto drop_lock;
    if(pthread_cond_init(&q.writable,NULL))goto drop_reader;
    if(!pthread_create(&thread,NULL,produce_items,&q)) {
        for(uint32_t i=0;i<count;i++) {
            pthread_mutex_lock(&q.lock);
            while(!q.used)pthread_cond_wait(&q.readable,&q.lock);
            uint32_t item=q.slots[i%capacity];
            --q.used;
            pthread_cond_signal(&q.writable);
            pthread_mutex_unlock(&q.lock);
            scratch[i]=consume(item);
        }
        if(pthread_join(thread,NULL))abort();
        memcpy(output,scratch,count*sizeof *output);
        status=0;
    }
    pthread_cond_destroy(&q.writable);
drop_reader:
    pthread_cond_destroy(&q.readable);
drop_lock:
    pthread_mutex_destroy(&q.lock);
    return status;
}

/* Handles are never recycled. The lock protects identity as well as contents. */
enum { CHANNEL_COUNT=32, CHANNEL_LIMIT=4096 };
struct channel {
    uint32_t handle, size, head, capacity, pending;
    int closed, cancelled;
    uint32_t values[CHANNEL_LIMIT];
};
static struct channel channels[CHANNEL_COUNT];
static pthread_mutex_t channel_lock=PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t channel_changed=PTHREAD_COND_INITIALIZER;
static uint32_t next_handle=1;

static struct channel *lookup_channel(uint32_t id) {
    if(id)for(unsigned i=0;i<CHANNEL_COUNT;i++)
        if(channels[i].handle==id)return &channels[i];
    return NULL;
}
uint32_t moraine_task_channel_open(uint32_t capacity) {
    if(!capacity || capacity>CHANNEL_LIMIT)return 0;
    uint32_t id=0;
    pthread_mutex_lock(&channel_lock);
    for(unsigned i=0;i<CHANNEL_COUNT && next_handle;i++) {
        if(channels[i].handle)continue;
        id=next_handle++;
        channels[i]=(struct channel){.handle=id,.capacity=capacity};
        break;
    }
    pthread_mutex_unlock(&channel_lock);
    return id;
}
static void push_channel(struct channel *q,uint32_t value) {
    q->values[(q->head+q->size)%q->capacity]=value;
    q->size++;
}
int32_t moraine_task_channel_send(uint32_t id,uint32_t value) {
    pthread_mutex_lock(&channel_lock);
    struct channel *q=lookup_channel(id);
    int32_t status=!q?1:q->closed?3:q->size+q->pending==q->capacity?2:0;
    if(!status)push_channel(q,value);
    pthread_mutex_unlock(&channel_lock);
    return status;
}
/* A slot stays pinned until its worker has stopped and publication is decided.
   Tickets share the channel handle sequence, so neither kind can alias the other. */
struct async_job {
    uint32_t (*worker)(uint32_t);
    uint32_t input, ticket;
    struct channel *destination;
    int cancelled;
};
static struct async_job jobs[GROUP_MAX_THREADS];
/* Round-robin channel slots, FIFO within each channel. All queue
   operations and channel reservations are protected by channel_lock. */
enum { WAIT_LIMIT=64 };
static struct async_job waiting[WAIT_LIMIT];
static unsigned waiting_count;
static unsigned next_channel;
/* Called with channel_lock held and waiting_count > 0. Each destination
   points into channels until all its pending reservations are released. */
static unsigned select_waiting(void) {
    unsigned best=0, distance=CHANNEL_COUNT;
    for(unsigned i=0;i<waiting_count;i++) {
        unsigned slot=(unsigned)(waiting[i].destination-channels);
        unsigned delta=(slot+CHANNEL_COUNT-next_channel)%CHANNEL_COUNT;
        if(delta<distance) {
            best=i;
            distance=delta;
            if(!delta)break;
        }
    }
    next_channel=(next_channel+distance+1)%CHANNEL_COUNT;
    return best;
}
static void remove_waiting(unsigned i) {
    --waiting_count;
    memmove(waiting+i,waiting+i+1,(waiting_count-i)*sizeof *waiting);
    waiting[waiting_count]=(struct async_job){0};
}
static void cancel_waiting(unsigned i) {
    --waiting[i].destination->pending;
    remove_waiting(i);
    pthread_cond_broadcast(&channel_changed);
}
static _Thread_local struct async_job *current_job;
int32_t moraine_task_task_cancelled(void) {
    pthread_mutex_lock(&channel_lock);
    int cancelled=current_job && (current_job->cancelled || current_job->destination->cancelled);
    pthread_mutex_unlock(&channel_lock);
    return cancelled;
}
int32_t moraine_task_task_cancel(uint32_t ticket) {
    int32_t status=1;
    pthread_mutex_lock(&channel_lock);
    for(unsigned i=0;ticket && i<GROUP_MAX_THREADS;i++) {
        if(jobs[i].ticket!=ticket)continue;
        jobs[i].cancelled=1;
        status=0;
        break;
    }
    for(unsigned i=0;status && ticket && i<waiting_count;i++) {
        if(waiting[i].ticket!=ticket)continue;
        cancel_waiting(i);
        status=0;
    }
    pthread_mutex_unlock(&channel_lock);
    return status;
}
int32_t moraine_task_channel_cancel(uint32_t id) {
    pthread_mutex_lock(&channel_lock);
    struct channel *q=lookup_channel(id);
    if(q) {
        q->closed=q->cancelled=1;
        for(unsigned i=waiting_count;i>0;i--)
            if(waiting[i-1].destination==q)cancel_waiting(i-1);
    }
    pthread_mutex_unlock(&channel_lock);
    return q?0:1;
}
static int32_t read_channel(uint32_t id,uint32_t *value,int wait,const struct timespec *deadline) {
    pthread_mutex_lock(&channel_lock);
    struct channel *q=lookup_channel(id);
    while(wait && q && !q->size && q->pending) {
        int rc=deadline?pthread_cond_timedwait(&channel_changed,&channel_lock,deadline):
                        pthread_cond_wait(&channel_changed,&channel_lock);
        q=lookup_channel(id);
        if(rc && q && !q->size && q->pending) {
            pthread_mutex_unlock(&channel_lock);
            return rc==ETIMEDOUT?5:4;
        }
    }
    int32_t status=!q?1:q->size?0:q->cancelled && !q->pending?6:q->closed && !q->pending?3:2;
    if(!status) {
        *value=q->values[q->head];
        q->head=(q->head+1)%q->capacity;
        q->size--;
    }
    pthread_mutex_unlock(&channel_lock);
    return status;
}
int32_t moraine_task_channel_close(uint32_t id) {
    pthread_mutex_lock(&channel_lock);
    struct channel *q=lookup_channel(id);
    if(q)q->closed=1;
    pthread_mutex_unlock(&channel_lock);
    return q?0:1;
}
int32_t moraine_task_channel_drop(uint32_t id) {
    pthread_mutex_lock(&channel_lock);
    struct channel *q=lookup_channel(id);
    int32_t status=!q?1:q->pending?4:0;
    if(!status)q->handle=0;
    pthread_mutex_unlock(&channel_lock);
    return status;
}
int32_t moraine_task_channel_receive(uint32_t id,uint32_t *value) {
    return read_channel(id,value,0,NULL);
}
int32_t moraine_task_channel_wait(uint32_t id,uint32_t *value) {
    return read_channel(id,value,1,NULL);
}
int32_t moraine_task_channel_timeout(uint32_t id,uint32_t ms,uint32_t *value) {
    struct timespec until;
    if(!timespec_get(&until,TIME_UTC))return 4;
    until.tv_sec+=ms/1000;
    until.tv_nsec+=(long)(ms%1000)*1000000L;
    if(until.tv_nsec>=1000000000L) {until.tv_nsec-=1000000000L; ++until.tv_sec;}
    return read_channel(id,value,1,&until);
}
static void *finish_async(void *arg) {
    struct async_job *job=arg;
    for(;;) {
        current_job=job;
        uint32_t result=moraine_task_task_cancelled()?0:job->worker(job->input);
        current_job=NULL;
        pthread_mutex_lock(&channel_lock);
        struct channel *q=job->destination;
        --q->pending;
        if(!q->cancelled && !job->cancelled)push_channel(q,result);
        int more=waiting_count!=0;
        if(more) {
            unsigned index=select_waiting();
            *job=waiting[index];
            remove_waiting(index);
        } else *job=(struct async_job){0};
        pthread_cond_broadcast(&channel_changed);
        pthread_mutex_unlock(&channel_lock);
        if(!more)break;
    }
    return NULL;
}
/* Pending work reserves capacity even after a cancellation request. */
static int32_t start_async(uint32_t (*worker)(uint32_t),uint32_t input,uint32_t id,uint32_t *ticket,int enqueue) {
    pthread_mutex_lock(&channel_lock);
    struct channel *q=lookup_channel(id);
    int32_t status=!q?1:q->closed?3:q->size+q->pending==q->capacity?2:4;
    if(ticket)*ticket=0;
    if(status==4 && (!ticket || next_handle)) {
        unsigned i=0;
        while(i<GROUP_MAX_THREADS && jobs[i].destination)++i;
        if(i==GROUP_MAX_THREADS && enqueue && ticket && waiting_count<WAIT_LIMIT) {
            *ticket=next_handle++;
            waiting[waiting_count++]=(struct async_job){worker,input,*ticket,q,0};
            ++q->pending;
            status=0;
        } else if(i<GROUP_MAX_THREADS) {
            struct async_job *job=&jobs[i];
            pthread_t thread;
            pthread_attr_t attr;
            if(pthread_attr_init(&attr))goto done;
            *job=(struct async_job){worker,input,ticket?next_handle:0,q,0};
            if(pthread_attr_setdetachstate(&attr,PTHREAD_CREATE_DETACHED) ||
               pthread_create(&thread,&attr,finish_async,job)) {
                *job=(struct async_job){0};
            } else {
                if(ticket)*ticket=next_handle++;
                ++q->pending;
                status=0;
            }
            pthread_attr_destroy(&attr);
        }
    }
done:
    pthread_mutex_unlock(&channel_lock);
    return status;
}
int32_t moraine_task_start(uint32_t (*worker)(uint32_t),uint32_t input,uint32_t id,uint32_t *ticket) {
    return start_async(worker,input,id,ticket,0);
}
int32_t moraine_task_schedule(uint32_t (*worker)(uint32_t),uint32_t input,uint32_t id,uint32_t *ticket) {
    return start_async(worker,input,id,ticket,1);
}
int32_t moraine_task_submit(uint32_t (*worker)(uint32_t),uint32_t input,uint32_t id) {
    return moraine_task_start(worker,input,id,NULL);
}
