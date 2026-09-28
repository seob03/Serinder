package com.serinder.ecampus.progress;

import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;

interface EcampusLearningProgressSyncRepository
        extends JpaRepository<EcampusLearningProgressSync, UUID> {}
