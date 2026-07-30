package com.serinder.ecampus.rag;

import java.util.Optional;
import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;

public interface EcampusDocumentRepository extends JpaRepository<EcampusDocument, Long> {
    Optional<EcampusDocument> findByUserIdAndSourceTypeAndExternalId(
            UUID userId,
            EcampusSourceType sourceType,
            String externalId);
}
