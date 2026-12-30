#include <mosquitto.h>
#include <mosquitto_broker.h>
#include <mosquitto_plugin.h>

#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#define MAX_CLIENTS 4096

struct client_bucket
{
    char *id;
    double tokens;
    double last_update;
};

static struct client_bucket buckets[MAX_CLIENTS];
static pthread_mutex_t bucket_mutex = PTHREAD_MUTEX_INITIALIZER;

static double rate = 100.0;
static double burst = 100.0;

static unsigned long accepted = 0;
static unsigned long rejected = 0;

static double monotonic_seconds(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (double)ts.tv_sec + (double)ts.tv_nsec / 1e9;
}

static int rate_limit_callback(int event, void *event_data, void *userdata)
{
    struct mosquitto_evt_acl_check *evt = event_data;
    const char *client_id;
    double now;
    int i;
    int slot = -1;
    (void)event;
    (void)userdata;

    if (!evt)
    {
        return MOSQ_ERR_PLUGIN_DEFER;
    }

    /* Allow subscriptions; rate-limit incoming publishes only. */
    if (evt->access == MOSQ_ACL_SUBSCRIBE ||
        evt->access == MOSQ_ACL_READ)
    {
        return MOSQ_ERR_SUCCESS;
    }

    if (evt->access != MOSQ_ACL_WRITE)
    {
        return MOSQ_ERR_PLUGIN_DEFER;
    }
    client_id = mosquitto_client_id(evt->client);
    if (!client_id)
    {
        return MOSQ_ERR_ACL_DENIED;
    }

    now = monotonic_seconds();

    pthread_mutex_lock(&bucket_mutex);

    for (i = 0; i < MAX_CLIENTS; i++)
    {
        if (buckets[i].id && strcmp(buckets[i].id, client_id) == 0)
        {
            slot = i;
            break;
        }

        if (!buckets[i].id && slot == -1)
        {
            slot = i;
        }
    }

    if (slot == -1)
    {
        rejected++;
        pthread_mutex_unlock(&bucket_mutex);
        return MOSQ_ERR_ACL_DENIED;
    }

    if (!buckets[slot].id)
    {
        buckets[slot].id = strdup(client_id);
        if (!buckets[slot].id)
        {
            rejected++;
            pthread_mutex_unlock(&bucket_mutex);
            return MOSQ_ERR_ACL_DENIED;
        }

        buckets[slot].tokens = burst;
        buckets[slot].last_update = now;
    }

    struct client_bucket *b = &buckets[slot];

    double elapsed = now - b->last_update;
    b->tokens += elapsed * rate;

    if (b->tokens > burst)
    {
        b->tokens = burst;
    }

    b->last_update = now;

    if (b->tokens >= 1.0)
    {
        b->tokens -= 1.0;
        accepted++;
        pthread_mutex_unlock(&bucket_mutex);
        return MOSQ_ERR_SUCCESS;
    }

    rejected++;

    if (rejected == 1 || rejected % 100000 == 0)
    {
        mosquitto_log_printf(
            MOSQ_LOG_NOTICE,
            "rate_limit: rejected=%lu accepted=%lu client=%s",
            rejected, accepted, client_id);
    }

    pthread_mutex_unlock(&bucket_mutex);
    return MOSQ_ERR_ACL_DENIED;
}

int mosquitto_plugin_version(int count, const int *versions)
{
    for (int i = 0; i < count; i++)
    {
        if (versions[i] == 5)
        {
            return 5;
        }
    }
    return -1;
}

int mosquitto_plugin_init(
    mosquitto_plugin_id_t *identifier,
    void **userdata,
    struct mosquitto_opt *options,
    int option_count)
{
    int i;

    (void)userdata;

    for (i = 0; i < option_count; i++)
    {
        if (!strcmp(options[i].key, "rate"))
        {
            rate = atof(options[i].value);
        }
        else if (!strcmp(options[i].key, "burst"))
        {
            burst = atof(options[i].value);
        }
    }

    if (rate <= 0.0 || burst < 1.0)
    {
        return 1;
    }

    int rc = mosquitto_callback_register(
        identifier,
        MOSQ_EVT_ACL_CHECK,
        rate_limit_callback,
        NULL,
        NULL);

    if (rc != MOSQ_ERR_SUCCESS)
    {
        return 1;
    }

    mosquitto_log_printf(
        MOSQ_LOG_NOTICE,
        "rate_limit: enabled rate=%.2f msg/s burst=%.2f",
        rate, burst);

    return 0;
}

int mosquitto_plugin_cleanup(
    void *userdata,
    struct mosquitto_opt *options,
    int option_count)
{
    (void)userdata;
    (void)options;
    (void)option_count;

    for (int i = 0; i < MAX_CLIENTS; i++)
    {
        free(buckets[i].id);
        buckets[i].id = NULL;
    }

    pthread_mutex_destroy(&bucket_mutex);
    return 0;
}
