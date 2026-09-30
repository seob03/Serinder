package com.serinder.ecampus;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.scheduling.concurrent.ThreadPoolTaskExecutor;

@Configuration
class EcampusSyncJobConfiguration {
    @Bean(name = "ecampusSyncExecutor")
    ThreadPoolTaskExecutor ecampusSyncExecutor() {
        ThreadPoolTaskExecutor executor = new ThreadPoolTaskExecutor();
        executor.setCorePoolSize(2);
        executor.setMaxPoolSize(4);
        executor.setQueueCapacity(20);
        executor.setThreadNamePrefix("ecampus-sync-");
        return executor;
    }
}
