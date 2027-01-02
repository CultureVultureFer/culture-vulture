import Header from "../../components/Header.jsx";
import Footer from "../../components/Footer.jsx";
import Filters from "./Filters";
import Events from "./Events";
import { useInfiniteQuery } from "@tanstack/react-query";
import { getEvents } from "../../api/events.js";
import { useState } from "react";

function HomePage() {
  const [search, setSearch] = useState("");
  const { fetchNextPage, hasNextPage, data, isLoading, isError, error } =
    useInfiniteQuery({
      queryKey: ["events", { search }],
      queryFn: getEvents,
      initialPageParam: 1,
      getNextPageParam: (lastPage, allPages, lastPageParam) => {
        if (!lastPage?.data?.next) {
          return undefined;
        }

        return lastPageParam + 1;
      },
    });

  return (
    <div className="flex flex-col min-h-screen">
      <Header onSearch={setSearch}></Header>

      <main className="grow">
        <Filters></Filters>

        <Events
          data={data}
          error={error}
          isError={isError}
          isLoading={isLoading}
          fetchNextPage={fetchNextPage}
          hasNextPage={hasNextPage}
        ></Events>
      </main>

      <Footer></Footer>
    </div>
  );
}

export default HomePage;
